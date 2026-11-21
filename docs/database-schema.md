# FridgeWise — Schéma de la base de données

Source de vérité : `database/migrations/0001_init.sql` (PostgreSQL via Supabase).

## Vue d'ensemble

```
auth.users (Supabase)
   │ 1─1  profiles               préférences, temps max, taille du foyer
   │ 1─n  inventory_items        un lot par ligne (quantité, unité, péremption)
   │ 1─n  recipes ──1─n recipe_ingredients ──n─0..1 inventory_items
   │ 1─n  shopping_list_items ──n─0..1 recipes
   │ 1─n  stock_movements        historique (écrit par trigger uniquement)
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
| category | text ≤ 60, null | |
| quantity | numeric(12,2) **> 0** | lot vide = ligne supprimée |
| unit | `measure_unit` | `g`, `ml`, `unit` |
| expiry_date | date, null | |
| expiry_is_estimated | bool | true = estimation (photo/LLM) |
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
| instructions | jsonb | liste d'étapes |
| llm_payload | jsonb, null | sortie validée du LLM (traçabilité, débogage) |
| status | `recipe_status` | `proposed` → `consumed` (ou `discarded`) |
| consumed_at | timestamptz | non null ⇔ status = consumed |

### `recipe_ingredients`
| Colonne | Type | Notes |
|---|---|---|
| recipe_id | uuid → recipes (cascade) | |
| inventory_item_id | uuid → inventory_items, null | **null = ingrédient manquant** |
| name, quantity, unit | | même unité que le lot lié, sinon `/consume` → 422 |

RLS : impossible de lier un ingrédient à un lot ou à une recette d'un autre utilisateur.

### `shopping_list_items`
`name`, `quantity` + `unit` (les deux ou aucun), `recipe_id` (null si ajout manuel), `is_checked`.

### `stock_movements` (lecture seule pour l'utilisateur)
`item_id` (sans clé étrangère : le lot peut être supprimé), `item_name`, `delta` (+/−), `unit`, `reason` (`add`, `adjust`, `consume`, `discard`), `recipe_id`.
Alimentée par un trigger sur `inventory_items` → permet plus tard des statistiques anti-gaspillage (quantités jetées vs consommées).

## Sécurité

- **RLS activée sur toutes les tables** : chaque politique compare `user_id` à `auth.uid()`.
- `anon` n'a aucun droit sur les tables ni sur `consume_recipe`.
- Le backend utilise la clé **anon** + le **jeton de l'utilisateur** : la RLS s'applique même si le backend a un bogue. La clé `service_role` n'est jamais utilisée par l'API.
- `stock_movements` n'est modifiable que par le trigger (`security definer`).

## Fonction `consume_recipe(p_recipe_id uuid) → jsonb`

Une seule transaction : verrouille la recette (`FOR UPDATE`, pas de double consommation), verrouille les lots dans un ordre stable (pas d'interblocage), vérifie unité et quantité, décrémente ou supprime les lots, journalise avec `reason = consume`, passe la recette à `consumed`. Erreurs `PT404` / `PT409` / `PT422` → statuts HTTP correspondants via PostgREST.

## Tests réalisés sur PostgreSQL 16 (auth Supabase simulée)

- Isolation entre deux utilisateurs (lecture, modification, consommation, liaison d'ingrédients).
- Insertion au nom d'un autre utilisateur refusée ; quantité négative refusée ; écriture directe dans le journal refusée.
- Consommation partielle, consommation exacte (lot supprimé), stock insuffisant (rollback complet), unité incompatible, double consommation.
- Rôle `anon` sans aucun accès ; suppression d'un compte en cascade sans erreur.
