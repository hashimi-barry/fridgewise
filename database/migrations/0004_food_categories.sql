-- =============================================================================
-- FridgeWise — Migration 0004 : catégories d'aliments en liste fermée
-- (décision d'équipe du 24 novembre : liste fermée, meilleure pour les filtres et le LLM)
--
-- inventory_items.category passe de texte libre au type public.food_category,
-- non nul, « autre » par défaut. Les valeurs existantes sont converties d'après
-- leur libellé ; ce qui n'est pas reconnu devient « autre ».
-- La même liste existe côté Python : backend/app/services/categories.py
-- =============================================================================

create type public.food_category as enum (
    'fruits', 'legumes', 'viandes', 'poissons', 'produits_laitiers', 'oeufs',
    'boulangerie', 'epicerie_seche', 'conserves', 'surgeles', 'condiments',
    'boissons', 'collations', 'autre'
);

alter table public.inventory_items
    add column category_new public.food_category not null default 'autre';

-- Conversion : minuscules, accents retirés, espaces -> '_', puis correspondance
update public.inventory_items i
set category_new = m.slug::public.food_category
from (values
    ('fruits', 'fruits'), ('fruit', 'fruits'),
    ('legumes', 'legumes'), ('legume', 'legumes'),
    ('viandes', 'viandes'), ('viande', 'viandes'), ('viandes_et_volailles', 'viandes'), ('volailles', 'viandes'),
    ('poissons', 'poissons'), ('poisson', 'poissons'), ('poissons_et_fruits_de_mer', 'poissons'),
    ('fruits_de_mer', 'poissons'),
    ('produits_laitiers', 'produits_laitiers'), ('produit_laitier', 'produits_laitiers'),
    ('oeufs', 'oeufs'), ('oeuf', 'oeufs'),
    ('boulangerie', 'boulangerie'), ('pain', 'boulangerie'),
    ('epicerie_seche', 'epicerie_seche'), ('epicerie', 'epicerie_seche'),
    ('conserves', 'conserves'), ('conserve', 'conserves'),
    ('surgeles', 'surgeles'), ('surgele', 'surgeles'),
    ('condiments', 'condiments'), ('condiments_et_sauces', 'condiments'), ('sauces', 'condiments'),
    ('boissons', 'boissons'), ('boisson', 'boissons'),
    ('collations', 'collations'), ('collation', 'collations')
) as m(label_key, slug)
where i.category is not null
  and m.label_key = trim(both '_' from regexp_replace(
        translate(replace(lower(btrim(i.category)), 'œ', 'oe'),
                  'àâäáãéèêëíìîïóòôöõúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn'),
        '[^a-z0-9]+', '_', 'g'));

alter table public.inventory_items drop column category;
alter table public.inventory_items rename column category_new to category;
