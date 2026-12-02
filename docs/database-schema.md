# FridgeWise — Schéma de la base de données

Source de vérité : `database/migrations/` (PostgreSQL 16 dans Docker, voir `docker-compose.yml`).

| Migration | Contenu |
|---|---|
| `0000_local_auth.sql` | rôles `anon`, `authenticated`, `fridgewise_api` ; schéma `auth` (comptes, sessions, `auth.uid()`) |
| `0001_init.sql` | tables de l'application, triggers, RLS, `consume_recipe()` |
| `0002_recipe_details.sql` | ordre des ingrédients (`position`), index sur `inventory_item_id`, `instructions` obligatoirement une liste JSON |
| `0003_shopping_list.sql` | fusion des doublons de la liste d'épicerie (`name_key` + 2 index uniques partiels), `recipes.shopping_list_added_at` |
| `0004_food_categories.sql` | type `food_category` (liste fermée), conversion des catégories texte existantes (inconnues → `autre`) |
| `0005_generation_log.sql` | journal des générations (livrable 7) : `generation_runs` et `generation_attempts`, en ajout seul |
| `0006_recipe_lost_lots.sql` | `recipe_ingredients.linked_to_stock` ; `consume_recipe()` refuse une recette dont un lot lié a été supprimé ou épuisé (B10) |
| `0007_recipe_details_llm.sql` | `recipes.justification`, `rating` (1 à 5), `rated_at` ; `recipe_ingredients.optional`, `substitute` (B1 à B3) |
| `0008_generation_usage.sql` | `generation_attempts.input_tokens`, `output_tokens`, `cost_usd` : jetons et coût estimé de chaque appel au LLM |

## Vue d'ensemble

```
auth.users (0000)
   │ 1─1  profiles               préférences, temps max, taille du foyer
   │ 1─n  inventory_items        un lot par ligne (quantité, unité, péremption)
   │ 1─n  recipes ──1─n recipe_ingredients ──n─0..1 inventory_items
   │ 1─n  shopping_list_items ──n─0..1 recipes
   │ 1─n  stock_movements        historique (écrit par trigger uniquement)
   │ 1─n  generation_runs ──1─n generation_attempts   journal des générations (ajout seul)
   │            └──n─0..1 recipes
```

## Tables

### `profiles`
| Colonne | Type | Notes |
|---|---|---|
| id | uuid PK → auth.users | créé automatiquement à l'inscription (trigger) |
| display_name | text ≤ 80 | |
| dietary_preferences | text[] | ex. `{végétarien, sans gluten}` |
| excluded_ingredients | text[] | jamais proposés par le LLM |
| max_prep_minutes | int 5–600, null | |
| household_size | int 1–20, défaut 1 | |

### `inventory_items`
| Colonne | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid → auth.users | défaut `auth.uid()` |
| name | text 1–120 | |
| category | `food_category`, défaut `autre` | liste fermée de 14 valeurs (0004) |
| quantity | numeric(12,2) **> 0** | lot vide = ligne supprimée |
| unit | `measure_unit` | `g`, `ml`, `unit` |
| expiry_date | date, null | |
| expiry_is_estimated | bool | true = date proposée (durée de la catégorie) et gardée par l'utilisateur ; repasse à false quand l'utilisateur modifie la date |
| source | `item_source` | `manual`, `photo` |
| created_at / updated_at | timestamptz | updated_at par trigger |

Index : `(user_id, expiry_date asc nulls last)` pour le tri par péremption.

### `recipes`
| Colonne | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid | défaut `auth.uid()` |
| title | text | |
| servings, prep_minutes | int, null | |
| instructions | jsonb | liste d'étapes (doit être un tableau JSON, 0002) |
| llm_payload | jsonb, null | sortie validée du LLM (traçabilité, débogage) |
| status | `recipe_status` | `proposed` → `consumed` (ou `discarded`) |
| consumed_at | timestamptz | non null ⇔ status = consumed |
| justification | text 1–1000, null | « Pourquoi cette recette ? », écrite par le LLM (0007) |
| rating, rated_at | smallint 1–5, timestamptz | note de l'utilisateur ; les deux null ou les deux remplis (0007) |

### `recipe_ingredients`
| Colonne | Type | Notes |
|---|---|---|
| recipe_id | uuid → recipes (cascade) | |
| inventory_item_id | uuid → inventory_items, null | **null = ingrédient manquant** |
| linked_to_stock | bool | rempli par un trigger : vrai si lié à un lot à la création, et le reste quand le lot disparaît (`on delete set null`). Vrai avec `inventory_item_id` null = lot supprimé ou épuisé : recette non consommable (0006) |
| name, quantity, unit | | même unité que le lot lié (vérifié par `POST /recipes`) |
| position | smallint 0–99 | ordre d'affichage (0002) |
| optional | bool | true = facultatif ; false = obligatoire (0007) |
| substitute | text 1–120, null | remplacement conseillé, en texte, sans lot lié (0007) |

RLS : impossible de lier un ingrédient à un lot ou à une recette d'un autre utilisateur.

### `shopping_list_items`
`name`, `quantity` + `unit` (les deux ou aucun), `recipe_id` (null si ajout manuel), `is_checked`, `name_key` (colonne générée : `lower(btrim(name))`, 0003).

Au plus un article non coché par (utilisateur, `name_key`, `unit`) : deux index uniques partiels, l'un pour `unit is not null`, l'autre pour `unit is null`. Un seul index sur `coalesce(unit::text, '')` serait refusé par PostgreSQL, car le cast d'un enum vers `text` n'est pas `IMMUTABLE`. Les ajouts utilisent `INSERT … ON CONFLICT` pour additionner les quantités.

`recipes.shopping_list_added_at` (0003) : date de l'ajout des ingrédients manquants à la liste ; null = pas encore ajoutés.

### `stock_movements` (lecture seule pour l'utilisateur)
`item_id` (sans clé étrangère : le lot peut être supprimé), `item_name`, `delta` (+/−), `unit`, `reason` (`add`, `adjust`, `consume`, `discard`), `recipe_id`.
Alimentée par un trigger sur `inventory_items` → permet plus tard des statistiques anti-gaspillage (quantités jetées vs consommées).

### `generation_runs` et `generation_attempts` (journal des générations, 0005)
Une ligne de `generation_runs` par appel à `POST /recipes/generate` ou `/recipes/target`, réussi ou non :

| Colonne | Type | Notes |
|---|---|---|
| mode | `generation_mode` | `generate`, `suggestion`, `target` |
| request | jsonb (objet, ≤ 2 Ko) | paramètres de la demande : `meal_type`, `available_minutes`, `dish` |
| provider, prompt_version | text | ex. `fake`, `v1` |
| outcome | `generation_outcome` | `accepted`, `rejected` (aucune tentative valide), `llm_unavailable`, `save_failed` (recette valide refusée à l'enregistrement) |
| recipe_id | uuid → recipes, `on delete set null` | seulement si `accepted` ; null en `/target` incomplet |
| final_errors | jsonb (liste) | erreurs qui ont arrêté la demande (vide si acceptée) |

Une ligne de `generation_attempts` par appel au LLM : `attempt` (1 à 3), `raw_output` (null si le LLM n'a pas répondu ; ≤ 60 000 caractères, au-delà le backend tronque), `accepted`, `errors` (liste `{field, code, message}` du validateur ; vide si acceptée), `input_tokens`, `output_tokens` (raisonnement compris) et `cost_usd` (0008 : estimation d'après le tarif public du modèle, pas la facture ; null en mode simulé ou sans réponse du LLM).

Exemples pour le rapport — taux d'acceptation au premier essai, coût et jetons par version du prompt et par mode, puis erreurs les plus fréquentes :

```sql
select r.prompt_version, r.mode, r.provider,
       count(distinct r.id) as demandes,
       count(*) filter (where a.attempt = 1 and a.accepted)::float / nullif(count(distinct r.id), 0) as premier_essai,
       round(avg(a.input_tokens)) as jetons_entree_moyens, round(avg(a.output_tokens)) as jetons_sortie_moyens,
       sum(a.cost_usd) / nullif(count(distinct r.id), 0) as cout_moyen_usd
from generation_runs r join generation_attempts a on a.run_id = r.id
group by 1, 2, 3 order by 1, 2, 3;

select e->>'code' as code, count(*) from generation_attempts a, jsonb_array_elements(a.errors) e
group by 1 order by 2 desc;
```

## Schéma `auth` (0000)

| Table | Contenu |
|---|---|
| `auth.users` | `id`, `email` (minuscules, unique), `password_hash` (argon2id), `raw_user_meta_data`, `last_sign_in_at` |
| `auth.refresh_tokens` | `token_hash` (SHA-256 du jeton), `expires_at`, `revoked_at` — rotation à chaque usage |

## Sécurité

- **Trois rôles.** `fridgewise_api` : rôle de connexion du backend, `NOINHERIT`, **aucun droit** sur les tables `public` ; il ne gère que `auth.users` et `auth.refresh_tokens`. `authenticated` : rôle pris (`SET LOCAL ROLE`) le temps d'une transaction pour un utilisateur donné ; c'est lui que visent les politiques RLS. `anon` : aucun droit.
- **RLS activée sur toutes les tables** : chaque politique compare `user_id` à `auth.uid()`, qui lit l'identifiant placé par le backend dans la transaction (`set_config('request.jwt.claim.sub', …, true)`). Ce réglage disparaît à la fin de la transaction.
- `authenticated` ne peut pas lire `auth.users` (mots de passe) ni les sessions.
- `stock_movements` n'est modifiable que par le trigger (`security definer`).
- Journal des générations en **ajout seul** : `authenticated` a `select` et `insert`, ni `update` ni `delete`. Les politiques d'insertion vérifient aussi que la recette liée et la demande parente appartiennent à l'utilisateur (une clé étrangère ignore la RLS).
- Compatibilité : `0001_init.sql` fonctionne aussi tel quel sur Supabase, si l'équipe veut y déployer plus tard (sans `0000`).

## Fonction `consume_recipe(p_recipe_id uuid) → jsonb`

Une seule transaction : verrouille la recette (`FOR UPDATE`, pas de double consommation), verrouille les lots dans un ordre stable (pas d'interblocage), vérifie unité et quantité, décrémente ou supprime les lots, journalise avec `reason = consume`, passe la recette à `consumed`. Erreurs `PT404` / `PT409` / `PT422` → statuts HTTP correspondants via PostgREST.

## Tests réalisés sur PostgreSQL 16 (`tests/integration/` + scénarios SQL)

- Isolation entre deux utilisateurs (lecture, modification, consommation, liaison d'ingrédients).
- Insertion au nom d'un autre utilisateur refusée ; quantité négative refusée ; écriture directe dans le journal refusée.
- Consommation partielle, consommation exacte (lot supprimé), stock insuffisant (rollback complet), unité incompatible, double consommation.
- Rôle `anon` sans aucun accès ; suppression d'un compte en cascade sans erreur.
- Le rôle de l'API, même avec ses identifiants, ne peut lire aucune table de l'application directement.
- Rotation des sessions, détection de réutilisation d'un jeton, déconnexion.
- Journal des générations : écrit pour une génération acceptée et rejetée, invisible d'un autre utilisateur, modification et suppression refusées, liaison à la recette ou à la demande d'un autre utilisateur refusée, conservé quand la recette est supprimée.
