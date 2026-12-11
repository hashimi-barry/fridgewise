-- =============================================================================
-- FridgeWise — Migration 0001 : schéma initial
-- Responsable : membre 2 (backend, inventaire, base de données)
--
-- Contenu :
--   1. Types énumérés (unités canoniques, sources, raisons de mouvement, statuts)
--   2. Tables : profiles, inventory_items, stock_movements, recipes,
--               recipe_ingredients, shopping_list_items
--   3. Triggers : updated_at, création du profil, journal des mouvements de stock
--   4. Row Level Security : chaque utilisateur ne voit que ses propres données
--   5. Fonction transactionnelle consume_recipe() (décrément du stock)
--
-- Conventions :
--   - Unités canoniques en base : 'g', 'ml', 'unit'. Les conversions (kg -> g,
--     l -> ml, etc.) sont faites par le backend AVANT l'écriture.
--   - Une ligne d'inventaire = un lot (même produit, même date de péremption).
--     Deux litres de lait achetés à des dates différentes = deux lignes.
--   - Une ligne dont la quantité tombe à 0 est supprimée (le mouvement reste
--     dans stock_movements).
--   - user_id prend par défaut auth.uid() : le client n'a jamais à l'envoyer.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Types
-- -----------------------------------------------------------------------------
create type public.measure_unit as enum ('g', 'ml', 'unit');
create type public.item_source as enum ('manual', 'photo');
create type public.movement_reason as enum ('add', 'adjust', 'consume', 'discard');
create type public.recipe_status as enum ('proposed', 'consumed', 'discarded');

-- -----------------------------------------------------------------------------
-- 2. Tables
-- -----------------------------------------------------------------------------

-- Profil et préférences (lus par le service de génération de repas — membre 4)
create table public.profiles (
    id                    uuid primary key references auth.users (id) on delete cascade,
    display_name          text check (char_length(display_name) <= 80),
    dietary_preferences   text[] not null default '{}',   -- ex. {'végétarien'}
    excluded_ingredients  text[] not null default '{}',   -- ingrédients à ne jamais proposer
    max_prep_minutes      integer check (max_prep_minutes between 5 and 600),
    household_size        integer not null default 1 check (household_size between 1 and 20),
    created_at            timestamptz not null default now(),
    updated_at            timestamptz not null default now()
);

-- Inventaire : un lot par ligne
create table public.inventory_items (
    id                   uuid primary key default gen_random_uuid(),
    user_id              uuid not null default auth.uid()
                             references auth.users (id) on delete cascade,
    name                 text not null check (char_length(btrim(name)) between 1 and 120),
    category             text check (char_length(category) <= 60),
    quantity             numeric(12, 2) not null check (quantity > 0),
    unit                 public.measure_unit not null,
    expiry_date          date,
    expiry_is_estimated  boolean not null default false,  -- true si estimée (photo/LLM)
    source               public.item_source not null default 'manual',
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);

-- Tri par péremption (flux de génération de repas, étape 1)
create index inventory_items_user_expiry_idx
    on public.inventory_items (user_id, expiry_date asc nulls last);

-- Recettes proposées par le service de génération, une fois validées par le backend
create table public.recipes (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid not null default auth.uid()
                      references auth.users (id) on delete cascade,
    title         text not null check (char_length(btrim(title)) between 1 and 200),
    servings      integer check (servings between 1 and 50),
    prep_minutes  integer check (prep_minutes between 1 and 1440),
    instructions  jsonb not null default '[]'::jsonb,  -- liste d'étapes (texte)
    llm_payload   jsonb,                               -- sortie validée du LLM (traçabilité)
    status        public.recipe_status not null default 'proposed',
    created_at    timestamptz not null default now(),
    consumed_at   timestamptz,
    constraint recipes_consumed_at_chk
        check ((status = 'consumed') = (consumed_at is not null))
);

create index recipes_user_created_idx on public.recipes (user_id, created_at desc);

-- Ingrédients d'une recette. inventory_item_id = null => ingrédient manquant.
create table public.recipe_ingredients (
    id                 uuid primary key default gen_random_uuid(),
    recipe_id          uuid not null references public.recipes (id) on delete cascade,
    user_id            uuid not null default auth.uid()
                           references auth.users (id) on delete cascade,
    inventory_item_id  uuid references public.inventory_items (id) on delete set null,
    name               text not null check (char_length(btrim(name)) between 1 and 120),
    quantity           numeric(12, 2) not null check (quantity > 0),
    unit               public.measure_unit not null
);

create index recipe_ingredients_recipe_idx on public.recipe_ingredients (recipe_id);

-- Liste d'épicerie
create table public.shopping_list_items (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null default auth.uid()
                    references auth.users (id) on delete cascade,
    name        text not null check (char_length(btrim(name)) between 1 and 120),
    quantity    numeric(12, 2) check (quantity > 0),
    unit        public.measure_unit,
    recipe_id   uuid references public.recipes (id) on delete set null,
    is_checked  boolean not null default false,
    created_at  timestamptz not null default now(),
    constraint shopping_qty_unit_chk check ((quantity is null) = (unit is null))
);

create index shopping_list_user_idx on public.shopping_list_items (user_id, is_checked);

-- Journal des mouvements de stock (écrit UNIQUEMENT par trigger)
-- item_id n'a volontairement pas de clé étrangère : le lot peut avoir été supprimé.
create table public.stock_movements (
    id          bigint generated always as identity primary key,
    user_id     uuid not null references auth.users (id) on delete cascade,
    item_id     uuid,
    item_name   text not null,
    delta       numeric(12, 2) not null check (delta <> 0),
    unit        public.measure_unit not null,
    reason      public.movement_reason not null,
    recipe_id   uuid references public.recipes (id) on delete set null,
    created_at  timestamptz not null default now()
);

create index stock_movements_user_created_idx
    on public.stock_movements (user_id, created_at desc);

-- -----------------------------------------------------------------------------
-- 3. Triggers
-- -----------------------------------------------------------------------------

-- 3a. updated_at automatique
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.updated_at := now();
    return new;
end;
$$;

create trigger profiles_set_updated_at
    before update on public.profiles
    for each row execute function public.set_updated_at();

create trigger inventory_items_set_updated_at
    before update on public.inventory_items
    for each row execute function public.set_updated_at();

-- 3b. Profil créé automatiquement à l'inscription
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    insert into public.profiles (id, display_name)
    values (new.id, left(new.raw_user_meta_data ->> 'display_name', 80));
    return new;
end;
$$;

create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();

-- 3c. Journal des mouvements de stock
-- La raison vient du contexte de transaction (fridgewise.reason) quand
-- consume_recipe() l'a défini ; sinon : insert => add, update => adjust,
-- delete => discard.
create or replace function public.log_stock_movement()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_ctx_reason text := nullif(current_setting('fridgewise.reason', true), '');
    v_recipe_id  uuid := nullif(current_setting('fridgewise.recipe_id', true), '')::uuid;
begin
    if tg_op = 'INSERT' then
        insert into public.stock_movements (user_id, item_id, item_name, delta, unit, reason)
        values (new.user_id, new.id, new.name, new.quantity, new.unit, 'add');
        return new;

    elsif tg_op = 'UPDATE' then
        if new.unit is distinct from old.unit then
            -- Changement d'unité : on sort l'ancien stock et on entre le nouveau
            insert into public.stock_movements (user_id, item_id, item_name, delta, unit, reason)
            values (old.user_id, old.id, old.name, -old.quantity, old.unit, 'adjust'),
                   (new.user_id, new.id, new.name,  new.quantity, new.unit, 'adjust');
        elsif new.quantity is distinct from old.quantity then
            insert into public.stock_movements
                (user_id, item_id, item_name, delta, unit, reason, recipe_id)
            values (new.user_id, new.id, new.name, new.quantity - old.quantity, new.unit,
                    coalesce(v_ctx_reason, 'adjust')::public.movement_reason, v_recipe_id);
        end if;
        return new;

    else -- DELETE
        -- Suppression en cascade du compte : rien à journaliser
        if not exists (select 1 from auth.users u where u.id = old.user_id) then
            return old;
        end if;
        insert into public.stock_movements
            (user_id, item_id, item_name, delta, unit, reason, recipe_id)
        values (old.user_id, old.id, old.name, -old.quantity, old.unit,
                coalesce(v_ctx_reason, 'discard')::public.movement_reason, v_recipe_id);
        return old;
    end if;
end;
$$;

create trigger inventory_items_log_movement
    after insert or update or delete on public.inventory_items
    for each row execute function public.log_stock_movement();

-- -----------------------------------------------------------------------------
-- 4. Row Level Security
-- -----------------------------------------------------------------------------
-- (select auth.uid()) plutôt que auth.uid() : évalué une seule fois par requête.

alter table public.profiles            enable row level security;
alter table public.inventory_items     enable row level security;
alter table public.recipes             enable row level security;
alter table public.recipe_ingredients  enable row level security;
alter table public.shopping_list_items enable row level security;
alter table public.stock_movements     enable row level security;

-- Privilèges explicites (ne pas dépendre des privilèges par défaut du projet)
-- Aucun accès anonyme aux données ; la RLS filtre ensuite les lignes.
revoke all on public.profiles, public.inventory_items, public.recipes,
              public.recipe_ingredients, public.shopping_list_items,
              public.stock_movements
    from anon;
grant usage on schema public to authenticated;
grant select, update                 on public.profiles            to authenticated;
grant select, insert, update, delete on public.inventory_items     to authenticated;
grant select, insert, update, delete on public.recipes             to authenticated;
grant select, insert, update, delete on public.recipe_ingredients  to authenticated;
grant select, insert, update, delete on public.shopping_list_items to authenticated;
grant select                         on public.stock_movements     to authenticated;

-- profiles : lecture et modification de son propre profil (création par trigger)
create policy profiles_select_own on public.profiles
    for select to authenticated using (id = (select auth.uid()));
create policy profiles_update_own on public.profiles
    for update to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));

-- inventory_items : CRUD complet sur ses propres lots
create policy inventory_select_own on public.inventory_items
    for select to authenticated using (user_id = (select auth.uid()));
create policy inventory_insert_own on public.inventory_items
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy inventory_update_own on public.inventory_items
    for update to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy inventory_delete_own on public.inventory_items
    for delete to authenticated using (user_id = (select auth.uid()));

-- recipes
create policy recipes_select_own on public.recipes
    for select to authenticated using (user_id = (select auth.uid()));
create policy recipes_insert_own on public.recipes
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy recipes_update_own on public.recipes
    for update to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy recipes_delete_own on public.recipes
    for delete to authenticated using (user_id = (select auth.uid()));

-- recipe_ingredients : la recette ET le lot référencé doivent appartenir à l'utilisateur
create policy recipe_ingredients_select_own on public.recipe_ingredients
    for select to authenticated using (user_id = (select auth.uid()));
create policy recipe_ingredients_insert_own on public.recipe_ingredients
    for insert to authenticated with check (
        user_id = (select auth.uid())
        and exists (select 1 from public.recipes r
                    where r.id = recipe_id and r.user_id = (select auth.uid()))
        and (inventory_item_id is null
             or exists (select 1 from public.inventory_items i
                         where i.id = inventory_item_id and i.user_id = (select auth.uid())))
    );
create policy recipe_ingredients_update_own on public.recipe_ingredients
    for update to authenticated
    using (user_id = (select auth.uid()))
    with check (
        user_id = (select auth.uid())
        and (inventory_item_id is null
             or exists (select 1 from public.inventory_items i
                         where i.id = inventory_item_id and i.user_id = (select auth.uid())))
    );
create policy recipe_ingredients_delete_own on public.recipe_ingredients
    for delete to authenticated using (user_id = (select auth.uid()));

-- shopping_list_items
create policy shopping_select_own on public.shopping_list_items
    for select to authenticated using (user_id = (select auth.uid()));
create policy shopping_insert_own on public.shopping_list_items
    for insert to authenticated with check (user_id = (select auth.uid()));
create policy shopping_update_own on public.shopping_list_items
    for update to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy shopping_delete_own on public.shopping_list_items
    for delete to authenticated using (user_id = (select auth.uid()));

-- stock_movements : lecture seule pour l'utilisateur (écriture par trigger uniquement)
create policy movements_select_own on public.stock_movements
    for select to authenticated using (user_id = (select auth.uid()));
revoke insert, update, delete on public.stock_movements from authenticated;

-- -----------------------------------------------------------------------------
-- 5. Consommation d'une recette (transaction unique)
-- -----------------------------------------------------------------------------
-- Appelée par le backend (POST /api/v1/recipes/{id}/consume).
-- SECURITY INVOKER : les politiques RLS s'appliquent, un utilisateur ne peut
-- consommer que ses recettes et ses lots.
-- Tout ou rien : si un seul ingrédient pose problème, rien n'est décrémenté.
-- Codes d'erreur PTxxx : le backend renvoie le statut HTTP xxx avec le message.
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

revoke execute on function public.consume_recipe(uuid) from public, anon;
grant execute on function public.consume_recipe(uuid) to authenticated;

-- Les fonctions de trigger ne doivent pas être appelables via l'API
revoke execute on function public.handle_new_user()    from public, anon, authenticated;
revoke execute on function public.log_stock_movement() from public, anon, authenticated;
