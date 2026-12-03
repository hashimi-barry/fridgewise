-- =============================================================================
-- FridgeWise — Migration 0006 : ingrédient dont le lot a disparu (bogue B10)
--
-- Avant : un lot supprimé, ou épuisé (supprimé à 0) par une autre recette,
-- passait inventory_item_id à null (on delete set null). L'ingrédient devenait
-- « manquant » comme un ingrédient à acheter, consume_recipe() l'ignorait, et la
-- recette se « préparait » quand même : une omelette sans ses œufs.
--
-- Maintenant : linked_to_stock retient qu'un ingrédient a été lié à un lot.
-- Lié puis sans lot = lot disparu : la recette n'est plus consommable (PT409).
-- =============================================================================

alter table public.recipe_ingredients
    add column linked_to_stock boolean not null default false;

-- Recettes existantes : seuls les liens encore présents sont connus.
-- (Un lot déjà disparu avant cette migration ne peut pas être retrouvé.)
update public.recipe_ingredients set linked_to_stock = true where inventory_item_id is not null;

alter table public.recipe_ingredients
    add constraint recipe_ingredient_link_consistent
    check (linked_to_stock or inventory_item_id is null);

-- Rempli par la base, jamais par le client : vrai dès qu'un lot est lié, et le reste
-- quand le lien passe à null (l'action « on delete set null » déclenche un UPDATE).
create or replace function public.track_recipe_ingredient_link()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    if tg_op = 'INSERT' then
        new.linked_to_stock := new.inventory_item_id is not null;
    else
        new.linked_to_stock := old.linked_to_stock or new.inventory_item_id is not null;
    end if;
    return new;
end;
$$;

create trigger recipe_ingredients_track_link
    before insert or update on public.recipe_ingredients
    for each row execute function public.track_recipe_ingredient_link();

-- -----------------------------------------------------------------------------
-- consume_recipe() : identique à 0001, plus le refus d'un lot disparu
-- -----------------------------------------------------------------------------
create or replace function public.consume_recipe(p_recipe_id uuid)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_status    public.recipe_status;
    v_ing       record;
    v_item      public.inventory_items%rowtype;
    v_remaining numeric(12, 2);
    v_consumed  jsonb := '[]'::jsonb;
    v_lost      text;
begin
    if auth.uid() is null then
        raise exception 'Authentification requise' using errcode = 'PT401';
    end if;

    -- Verrou sur la recette : empêche une double consommation simultanée
    select r.status into v_status
    from public.recipes r
    where r.id = p_recipe_id
    for update;

    if not found then
        raise exception 'Recette introuvable' using errcode = 'PT404';
    end if;
    if v_status <> 'proposed' then
        raise exception 'Recette non consommable (statut actuel : %)', v_status
            using errcode = 'PT409';
    end if;

    -- Lot lié à la création, supprimé ou épuisé depuis (B10)
    select ri.name into v_lost
    from public.recipe_ingredients ri
    where ri.recipe_id = p_recipe_id
      and ri.linked_to_stock
      and ri.inventory_item_id is null
    order by ri.position
    limit 1;

    if v_lost is not null then
        raise exception 'Ingrédient « % » : le lot a été supprimé ou épuisé depuis la proposition', v_lost
            using errcode = 'PT409';
    end if;

    perform set_config('fridgewise.reason', 'consume', true);
    perform set_config('fridgewise.recipe_id', p_recipe_id::text, true);

    -- Ordre stable des verrous (par id de lot) pour éviter les interblocages
    for v_ing in
        select ri.inventory_item_id as item_id,
               ri.unit,
               min(ri.name)         as name,
               sum(ri.quantity)     as qty
        from public.recipe_ingredients ri
        where ri.recipe_id = p_recipe_id
          and ri.inventory_item_id is not null
        group by ri.inventory_item_id, ri.unit
        order by ri.inventory_item_id
    loop
        select * into v_item
        from public.inventory_items i
        where i.id = v_ing.item_id
        for update;

        if not found then
            raise exception 'Ingrédient « % » : lot absent de l''inventaire', v_ing.name
                using errcode = 'PT409';
        end if;
        if v_item.unit <> v_ing.unit then
            raise exception 'Ingrédient « % » : unité % incompatible avec le stock (%)',
                v_ing.name, v_ing.unit, v_item.unit
                using errcode = 'PT422';
        end if;
        if v_item.quantity < v_ing.qty then
            raise exception 'Ingrédient « % » : stock insuffisant (% % disponibles, % % requis)',
                v_ing.name, v_item.quantity, v_item.unit, v_ing.qty, v_ing.unit
                using errcode = 'PT409';
        end if;

        v_remaining := v_item.quantity - v_ing.qty;
        if v_remaining = 0 then
            delete from public.inventory_items where id = v_item.id;
        else
            update public.inventory_items set quantity = v_remaining where id = v_item.id;
        end if;

        v_consumed := v_consumed || jsonb_build_object(
            'item_id',   v_item.id,
            'name',      v_item.name,
            'quantity',  v_ing.qty,
            'unit',      v_item.unit,
            'remaining', v_remaining
        );
    end loop;

    update public.recipes
    set status = 'consumed', consumed_at = now()
    where id = p_recipe_id;

    perform set_config('fridgewise.reason', '', true);
    perform set_config('fridgewise.recipe_id', '', true);

    return jsonb_build_object('recipe_id', p_recipe_id, 'consumed', v_consumed);
end;
$$;
