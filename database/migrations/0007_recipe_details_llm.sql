-- =============================================================================
-- FridgeWise — Migration 0007 : détails de la recette générée et note (B1 à B3)
--
-- Jusqu'ici, la justification, le statut des ingrédients (obligatoire /
-- facultatif) et les substituts proposés par le LLM n'étaient gardés que dans
-- llm_payload, que l'API ne renvoie pas : l'écran Recette ne pouvait pas les
-- afficher. Ils deviennent des colonnes, et la recette reçoit une note de 1 à 5.
-- =============================================================================

alter table public.recipes
    -- « Pourquoi cette recette ? » (ex. « Les épinards périment demain »)
    add column justification text check (char_length(btrim(justification)) between 1 and 1000),
    -- Note de l'utilisateur, 1 à 5 ; null tant qu'il n'a pas noté
    add column rating smallint check (rating between 1 and 5),
    add column rated_at timestamptz,
    add constraint recipe_rated_at_with_rating check ((rating is null) = (rated_at is null));

alter table public.recipe_ingredients
    -- true = facultatif (la recette se fait sans) ; false = obligatoire
    add column optional boolean not null default false,
    -- Remplacement conseillé, en texte : pas de lot lié, pas garanti en stock
    add column substitute text check (char_length(btrim(substitute)) between 1 and 120);
