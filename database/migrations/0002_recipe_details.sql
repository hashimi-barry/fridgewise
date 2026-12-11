-- =============================================================================
-- FridgeWise — Migration 0002 : détails des recettes (membre 2)
--
--   - position : garde l'ordre des ingrédients tel que proposé par la recette
--   - index sur inventory_item_id : la suppression d'un lot met à null les
--     ingrédients qui le référencent (on delete set null) ; sans index, PostgreSQL
--     parcourt toute la table recipe_ingredients à chaque suppression
--   - instructions doit être une liste JSON
-- =============================================================================

alter table public.recipe_ingredients
    add column position smallint not null default 0 check (position between 0 and 99);

create index recipe_ingredients_item_idx
    on public.recipe_ingredients (inventory_item_id)
    where inventory_item_id is not null;

alter table public.recipes
    add constraint recipes_instructions_is_array
        check (jsonb_typeof(instructions) = 'array');
