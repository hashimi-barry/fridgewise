# FridgeWise — Contrats d'API (v1)

> **Statut : proposition du membre 2, à valider par l'équipe au jour 1.**
> Sections 1 à 5 : implémentées (backend, inventaire, auth). Section 6 : propositions pour les membres 3 et 4.

## 0. Conventions communes

| Élément | Convention |
|---|---|
| Préfixe | `/api/v1` |
| Format | JSON, UTF-8. Noms de champs en `snake_case` |
| Authentification | En-tête `Authorization: Bearer <access_token>` sur toutes les routes sauf `/auth/signup`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/health` |
| Identifiants | UUID (chaînes) |
| Dates | `YYYY-MM-DD` ; horodatages ISO 8601 avec fuseau |
| Quantités | Nombres JSON (ex. `1500.0`), arrondis au centième |
| Unités stockées | **`g`, `ml`, `unit`** uniquement |
| Unités acceptées en entrée | `g`, `kg`, `ml`, `cl`, `dl`, `l`, `unit`, `pièce(s)`, `pc`… → converties automatiquement (1,5 kg → 1500 g) |
| Documentation interactive | `http://localhost:8000/docs` (Swagger généré par FastAPI) |

### Format des erreurs (toutes les routes)

```json
{ "error": { "code": "validation_error", "message": "Données invalides", "details": [ { "field": "quantity", "message": "..." } ] } }
```

| HTTP | `code` | Quand |
|---|---|---|
| 401 | `unauthenticated`, `token_expired`, `invalid_credentials`, `invalid_refresh_token` | Jeton absent ou invalide ; jeton d'accès expiré (→ `/auth/refresh`) ; mauvais identifiants |
| 403 | `forbidden` | Accès refusé par la RLS |
| 404 | `not_found` | Ressource absente (ou appartenant à un autre utilisateur) |
| 409 | `conflict`, `email_taken` | Stock insuffisant, recette déjà consommée ; courriel déjà inscrit |
| 422 | `validation_error`, `unprocessable`, `constraint_violation` | Corps invalide, unité incompatible |
| 429 | `rate_limited` | Trop de tentatives de connexion |
| 500 / 503 | `database_error`, `database_unavailable` | Erreur interne ; base PostgreSQL arrêtée |

**Règle pour le frontend :** afficher `error.message` à l'utilisateur ; utiliser `error.code` pour la logique (ex. `token_expired` → appeler `/auth/refresh`, puis renvoyer à la connexion si ça échoue).

---

## 1. Authentification — membre 2

Comptes gérés par le backend (pas de service externe, pas de confirmation par courriel).

| Méthode | Endpoint | Corps | Réponse |
|---|---|---|---|
| POST | `/auth/signup` | `{email, password (8 à 128), display_name?}` | 201 `SignUpResponse` (connecté directement) ; 409 si le courriel existe |
| POST | `/auth/login` | `{email, password}` | 200 `AuthSession` ; 401 sinon |
| POST | `/auth/refresh` | `{refresh_token}` | 200 nouvelle `AuthSession` |
| POST | `/auth/logout` | `{refresh_token}` | 204 |
| GET | `/auth/me` | — | 200 `{id, email}` |

```json
// AuthSession
{ "access_token": "eyJ...", "refresh_token": "abc", "expires_in": 3600, "token_type": "bearer",
  "user": { "id": "uuid", "email": "a@exemple.com" } }

// SignUpResponse
{ "user": { "id": "uuid", "email": "a@exemple.com" }, "session": { ...AuthSession }, "email_confirmation_required": false }
```

- `access_token` : valide 60 minutes, à envoyer dans `Authorization: Bearer ...`.
- `refresh_token` : **à usage unique**. Chaque appel à `/auth/refresh` renvoie un nouveau
  `refresh_token` qui remplace l'ancien. Réutiliser un ancien jeton déconnecte toutes les sessions.
- Le frontend conserve les deux jetons côté serveur (ex. `st.session_state` avec Streamlit).
- Compte de démo local : `demo@fridgewise.dev` / `demo1234`.

## 2. Profil et préférences — membre 2 (lu par le membre 4)

| Méthode | Endpoint | Corps | Réponse |
|---|---|---|---|
| GET | `/profile` | — | 200 `Profile` |
| PATCH | `/profile` | champs à modifier | 200 `Profile` |

```json
{ "id": "uuid", "display_name": "Alex", "dietary_preferences": ["végétarien"],
  "excluded_ingredients": ["arachides"], "max_prep_minutes": 30, "household_size": 2,
  "created_at": "...", "updated_at": "..." }
```

## 3. Inventaire — membre 2

| Méthode | Endpoint | Description | Succès |
|---|---|---|---|
| GET | `/inventory` | Liste triée par péremption (sans date en dernier). Filtres : `?expiring_within_days=3`, `?category=Légumes` | 200 `InventoryItem[]` |
| GET | `/inventory/{id}` | Un aliment | 200 |
| POST | `/inventory` | Ajout manuel | 201 `InventoryItem` |
| POST | `/inventory/batch` | Ajout groupé (1 à 50), tout ou rien — après confirmation de l'extraction photo | 201 `InventoryItem[]` |
| PATCH | `/inventory/{id}` | Modification partielle | 200 |
| DELETE | `/inventory/{id}` | Suppression (aliment jeté) | 204 |

### Entrée — `InventoryItemCreate`

```json
{ "name": "Lait 2 %", "category": "Produits laitiers", "quantity": 2, "unit": "l",
  "expiry_date": "2026-11-28", "expiry_is_estimated": false, "source": "manual" }
```

- Obligatoires : `name`, `quantity` (> 0), `unit`.
- `source` : `manual` (défaut) ou `photo`.
- `expiry_is_estimated: true` quand la date vient d'une estimation (LLM / photo) : le frontend doit l'afficher comme **estimation**, pas comme garantie.
- Champs inconnus refusés (ex. envoyer `user_id` → 422). L'utilisateur est déduit du jeton.

### PATCH — règles

- Seuls les champs envoyés changent. `{}` → 422.
- `unit` doit être envoyé **avec** `quantity` (sinon conversion ambiguë → 422).
- `expiry_date: null` efface la date ; `name: null` ou `quantity: null` → 422.

### Sortie — `InventoryItem`

```json
{ "id": "uuid", "name": "Lait 2 %", "category": "Produits laitiers",
  "quantity": 2000.0, "unit": "ml",
  "expiry_date": "2026-11-23", "expiry_is_estimated": false, "source": "manual",
  "created_at": "2026-11-21T11:00:00Z", "updated_at": "2026-11-21T11:00:00Z",
  "days_until_expiry": 2, "expiry_status": "expiring_soon" }
```

`expiry_status` : `expired` (< 0 jour), `expiring_soon` (≤ 3 jours, configurable), `ok`, `unknown` (pas de date).

**Lots :** une ligne = un lot. Deux cartons de lait avec des dates différentes = deux lignes. C'est voulu, pour consommer en priorité celui qui périme en premier.

## 4. Consommation d'une recette — membres 2 et 4

`POST /recipes/{recipe_id}/consume` (sans corps)

Prérequis (membre 4) : la recette est enregistrée dans `recipes` avec ses lignes `recipe_ingredients`. Chaque ingrédient pris dans le stock porte `inventory_item_id` ; les ingrédients manquants ont `inventory_item_id = null` et sont ignorés par la consommation.

```json
// 200
{ "recipe_id": "uuid", "consumed": [
  { "item_id": "uuid", "name": "Lait 2 %", "quantity": 300.0, "unit": "ml", "remaining": 1700.0 } ] }
```

| Erreur | Cas |
|---|---|
| 404 | Recette inexistante ou d'un autre utilisateur |
| 409 | Recette déjà consommée ; stock insuffisant ; lot supprimé entre-temps |
| 422 | Unité de l'ingrédient ≠ unité du lot (ex. `g` contre `ml`) |

**Tout ou rien :** si une seule ligne échoue, aucun stock n'est modifié. Un lot qui tombe à 0 est supprimé de l'inventaire (le mouvement reste dans l'historique).

## 5. Santé

`GET /health` → `{"status": "ok"}` (sans authentification).

---

## 6. Propositions pour les autres modules (à confirmer avec les membres 3 et 4)

### `POST /ai/extract` — membre 3

`multipart/form-data`, champ `image` (JPEG/PNG/WebP, ≤ 5 Mo). Réponse proposée, **directement réutilisable** comme corps de `POST /inventory/batch` après confirmation :

```json
{ "items": [
  { "name": "Yogourt grec", "quantity": 750, "unit": "g", "category": "Produits laitiers",
    "expiry_date": "2026-12-02", "expiry_is_estimated": true, "source": "photo",
    "confidence": 0.82 } ],
  "warnings": ["Quantité illisible pour « pain »"] }
```

Le frontend retire `confidence` avant l'envoi à `/inventory/batch` (champ inconnu → 422), ou on l'ignore côté backend : **à décider ensemble**.

### `POST /recipes/generate` — membre 4

Le backend fournit au service de génération l'inventaire trié (`GET /inventory`) et le profil (`GET /profile`). La recette validée est enregistrée dans `recipes` + `recipe_ingredients` (voir `docs/database-schema.md`) et renvoyée avec son `id`, nécessaire pour `/consume`.

### `GET /shopping-list` — membre 4 + backend

La table `shopping_list_items` existe déjà (`name`, `quantity`, `unit`, `recipe_id`, `is_checked`). Endpoints CRUD à définir.

## Questions à trancher au jour 1

1. Frontend Python : quel framework exactement (Streamlit, NiceGUI, Reflex) ? Impact : stockage des jetons côté serveur.
2. Catégories : texte libre ou liste fermée (meilleur pour les filtres et le LLM) ?
3. `confidence` de l'extraction : accepté par `/inventory/batch` ou retiré par le frontend ?
4. Seuil « bientôt périmé » : 3 jours par défaut, ça convient ?
