-- =============================================================================
-- FridgeWise — Migration 0003 : liste d'épicerie (membre 2)
--
--   - name_key : nom normalisé (minuscules, sans espaces autour) pour repérer
--     les doublons : « Lait », « lait » et « lait  » sont le même article
--   - au plus UN article non coché par (nom, unité) et par utilisateur : ajouter
--     « lait 500 ml » à « lait 1 l » donne « lait 1500 ml » (INSERT ... ON CONFLICT)
--     Deux index partiels, parce qu'un index sur coalesce(unit::text, '') est
--     refusé par PostgreSQL (le cast d'un enum vers text n'est pas IMMUTABLE).
--   - recipes.shopping_list_added_at : empêche d'ajouter deux fois les
--     ingrédients manquants d'une même recette (quantités doublées)
-- =============================================================================

alter table public.shopping_list_items
    add column name_key text generated always as (lower(btrim(name))) stored;

-- Les éventuels doublons existants (créés avant cette migration) sont fusionnés
with merged as (
    select min(id::text)::uuid as keep_id, user_id, lower(btrim(name)) as k, unit,
           sum(quantity) as total, array_agg(id) as ids
    from public.shopping_list_items
    where not is_checked
    group by user_id, lower(btrim(name)), unit
    having count(*) > 1
), updated as (
    update public.shopping_list_items s
    set quantity = m.total
    from merged m
    where s.id = m.keep_id
    returning s.id
)
delete from public.shopping_list_items s
using merged m
where s.id = any(m.ids) and s.id <> m.keep_id;

create unique index shopping_unique_with_unit
    on public.shopping_list_items (user_id, name_key, unit)
    where not is_checked and unit is not null;

create unique index shopping_unique_without_unit
    on public.shopping_list_items (user_id, name_key)
    where not is_checked and unit is null;

alter table public.recipes
    add column shopping_list_added_at timestamptz;
