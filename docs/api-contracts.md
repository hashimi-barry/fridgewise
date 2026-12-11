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
| 409 | `conflict`, `email_taken`, `duplicate`, `already_added` | Stock insuffisant, recette déjà consommée ; courriel déjà inscrit ; doublon dans la liste d'épicerie ; recette déjà ajoutée à la liste |
| 422 | `validation_error`, `unprocessable`, `constraint_violation`, `invalid_recipe`, `generation_failed`, `empty_inventory` | Corps invalide, unité incompatible ; recette refusée par les règles (`details` = problèmes) ; aucune recette générée valide après 3 tentatives |
| 502 | `llm_unavailable` | Le LLM n'a pas répondu (génération) |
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
| GET | `/inventory` | Liste triée par péremption (sans date en dernier). Filtres : `?expiring_within_days=3`, `?category=legumes` | 200 `InventoryItem[]` |
| GET | `/inventory/{id}` | Un aliment | 200 |
| POST | `/inventory` | Ajout manuel | 201 `InventoryItem` |
| POST | `/inventory/batch` | Ajout groupé (1 à 50), tout ou rien — après confirmation de l'extraction photo | 201 `InventoryItem[]` |
| PATCH | `/inventory/{id}` | Modification partielle | 200 |
| DELETE | `/inventory/{id}` | Suppression (aliment jeté) | 204 |

### Entrée — `InventoryItemCreate`

```json
{ "name": "Lait 2 %", "category": "produits_laitiers", "quantity": 2, "unit": "l",
  "expiry_date": "2026-11-28", "expiry_is_estimated": false, "source": "manual" }
```

- Obligatoires : `name`, `quantity` (> 0), `unit`.
- `source` : `manual` (défaut) ou `photo`.
- `category` : une valeur de la liste fermée (section 3 bis), `autre` par défaut. Le libellé est aussi accepté (« Produits laitiers », « oeuf »…), sans tenir compte des majuscules ni des accents. Une catégorie inconnue → 422.
- `expiry_is_estimated: true` quand la date est une **proposition** (durée de la catégorie, voir section 3 bis) que l'utilisateur a gardée : le frontend l'affiche comme **estimation**, pas comme garantie. Dans `PATCH`, une date modifiée sans `expiry_is_estimated` est une date saisie par l'utilisateur : l'indicateur repasse à `false`.
- Champs inconnus refusés (ex. envoyer `user_id` → 422). L'utilisateur est déduit du jeton.

### PATCH — règles

- Seuls les champs envoyés changent. `{}` → 422.
- `unit` doit être envoyé **avec** `quantity` (sinon conversion ambiguë → 422).
- `expiry_date: null` efface la date ; `name: null` ou `quantity: null` → 422.

### Sortie — `InventoryItem`

```json
{ "id": "uuid", "name": "Lait 2 %", "category": "produits_laitiers", "category_label": "Produits laitiers",
  "quantity": 2000.0, "unit": "ml",
  "expiry_date": "2026-11-23", "expiry_is_estimated": false, "source": "manual",
  "created_at": "2026-11-21T11:00:00Z", "updated_at": "2026-11-21T11:00:00Z",
  "days_until_expiry": 2, "expiry_status": "expiring_soon" }
```

`expiry_status` : `expired` (< 0 jour), `expiring_soon` (≤ 3 jours, configurable), `ok`, `unknown` (pas de date).

**Lots :** une ligne = un lot. Deux cartons de lait avec des dates différentes = deux lignes. C'est voulu, pour consommer en priorité celui qui périme en premier.

## 3 bis. Catégories d'aliments (liste fermée)

`GET /categories` (sans authentification) → `[{"value": "fruits", "label": "Fruits", "shelf_life_days": 5}, …]`. Le frontend s'en sert pour les menus déroulants, et le membre 3 pour son prompt d'extraction.

`shelf_life_days` : durée de conservation **proposée** pour un aliment sans date imprimée (fruits et légumes en vrac, produit photographié). Le frontend pré-remplit aujourd'hui + ce nombre de jours, marqué `expiry_is_estimated: true`, et l'utilisateur le corrige s'il veut ; `null` = pas de proposition, l'utilisateur saisit la date ou la laisse vide (statut `unknown`). Viandes, poissons, œufs et produits laitiers : bas des fourchettes du [Cold Food Storage Chart](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts) (USDA/FDA) ; autres catégories : valeurs prudentes de l'équipe. Tout est à valider par l'équipe, et elles sont toutes dans `SHELF_LIFE_DAYS` (`app/services/categories.py`).

| `value` | `label` | `shelf_life_days` |
|---|---|---|
| `fruits` | Fruits | 5 |
| `legumes` | Légumes | 5 |
| `viandes` | Viandes et volailles | 1 |
| `poissons` | Poissons et fruits de mer | 1 |
| `produits_laitiers` | Produits laitiers | 7 |
| `oeufs` | Œufs | 21 |
| `boulangerie` | Boulangerie | 3 |
| `epicerie_seche` | Épicerie sèche | 180 |
| `conserves` | Conserves | 365 |
| `surgeles` | Surgelés | 90 |
| `condiments` | Condiments et sauces | 30 |
| `boissons` | Boissons | `null` |
| `collations` | Collations | 30 |
| `autre` | Autre | `null` |

Ajouter ou renommer une catégorie demande deux changements : `app/services/categories.py` et une migration sur le type `food_category`.

## 4. Recettes — membre 2 (utilisé par le membre 4)

Cycle de vie : `proposed` → `consumed` (via `/consume`) ou `discarded` (via `/discard`).

| Méthode | Endpoint | Description | Succès |
|---|---|---|---|
| POST | `/recipes` | Enregistre une recette produite par le service de génération, après validation | 201 `Recipe` |
| GET | `/recipes` | Liste, plus récentes d'abord. `?status=proposed\|consumed\|discarded`, `?limit=20` (max. 100) | 200 `RecipeSummary[]` |
| GET | `/recipes/{id}` | Détail, avec le stock actuel de chaque ingrédient | 200 `Recipe` |
| POST | `/recipes/{id}/consume` | L'utilisateur a préparé la recette : décrément du stock, tout ou rien | 200 |
| POST | `/recipes/{id}/discard` | L'utilisateur refuse la proposition ; le stock n'est pas touché | 200 `Recipe` |
| PUT | `/recipes/{id}/rating` | Note de 1 à 5 : `{"rating": 4}` ; `{"rating": null}` l'efface ; une nouvelle note remplace l'ancienne. 409 `conflict` si la recette est rejetée | 200 `Recipe` |

### Entrée — `RecipeCreate`

```json
{ "title": "Omelette aux épinards", "servings": 2, "prep_minutes": 15,
  "instructions": ["Battre les oeufs", "Faire revenir les épinards", "Cuire 5 min"],
  "ingredients": [
    { "name": "Oeufs",     "quantity": 4,   "unit": "unit", "inventory_item_id": "uuid-du-lot" },
    { "name": "Épinards",  "quantity": 0.1, "unit": "kg",   "inventory_item_id": "uuid-du-lot" },
    { "name": "Ciboulette","quantity": 10,  "unit": "g",    "inventory_item_id": null,
      "optional": true, "substitute": "Persil séché" } ],
  "justification": "Les épinards périment demain",
  "llm_payload": { "model": "...", "raw": "..." } }
```

- `instructions` : 1 à 50 étapes ; `ingredients` : 1 à 50, **l'ordre est conservé**.
- `inventory_item_id` : le lot du stock utilisé (son `id` dans `GET /inventory`). `null` = ingrédient manquant, à acheter.
- Unités converties comme pour l'inventaire (0,1 kg → 100 g). Pour un ingrédient lié, l'unité **après conversion** doit être celle du lot.
- `optional` (défaut `false`) : ingrédient facultatif, la recette se fait sans. `substitute` (optionnel, 1 à 120 caractères) : remplacement conseillé, en texte, sans lot lié ; il est lui aussi contrôlé contre les ingrédients exclus.
- `justification` (optionnelle, 1 à 1000 caractères) : « Pourquoi cette recette ? », écrite par le LLM.
- `llm_payload` (optionnel, max. 64 Ko) : la sortie brute du LLM, gardée pour le débogage et la présentation. Elle n'est pas renvoyée par l'API.

### Règles vérifiées par le backend avant l'enregistrement

Tout est vérifié dans une seule transaction. Au moindre problème, **rien n'est enregistré** et l'API répond 422 `invalid_recipe`, avec un élément par problème dans `details` :

```json
{ "error": { "code": "invalid_recipe", "message": "Recette refusée par les règles de validation", "details": [
  { "field": "ingredients.1.quantity", "code": "insufficient_stock", "message": "« Oeufs » : 8.00 unit demandés, 6.00 disponibles" },
  { "field": "ingredients.3.name", "code": "excluded_ingredient", "message": "« Huile d'arachide » contient un ingrédient exclu par l'utilisateur (« arachides »)" } ] } }
```

| `code` | Règle |
|---|---|
| `item_not_found` | Le lot n'existe pas ou appartient à un autre utilisateur |
| `unit_mismatch` | Unité de l'ingrédient ≠ unité du lot |
| `insufficient_stock` | Quantité demandée > stock. Si un lot sert à deux ingrédients, les quantités sont additionnées |
| `excluded_ingredient` | Le nom, ou le substitut (`field` : `ingredients.N.substitute`), contient un terme de `excluded_ingredients` du profil. Majuscules, accents et pluriel simple ignorés |

Le contrôle des ingrédients exclus est un **filet de sécurité**, pas une garantie. Il ne connaît pas les synonymes (« cacahuète » ne correspond pas à « arachide »). Il peut aussi être trop strict : « lait de coco » est refusé si « lait » est exclu. Le service de génération doit donc déjà respecter les exclusions dans son prompt. En cas de 422, le membre 4 peut corriger la recette ou en générer une autre à partir de `details`.

Ces règles sont des fonctions Python pures dans `app/services/recipes.py` (`check_stock`, `find_excluded_ingredients`). Le membre 4 peut les appeler pour valider une proposition **avant** de l'envoyer.

### Sortie — `Recipe`

```json
{ "id": "uuid", "title": "Omelette aux épinards", "servings": 2, "prep_minutes": 15,
  "instructions": ["Battre les oeufs", "..."], "status": "proposed",
  "created_at": "...", "consumed_at": null,
  "ingredients": [
    { "id": "uuid", "position": 0, "name": "Oeufs", "quantity": 4.0, "unit": "unit",
      "inventory_item_id": "uuid", "is_missing": false, "lot_removed": false, "available_quantity": 6.0,
      "optional": false, "substitute": null },
    { "id": "uuid", "position": 2, "name": "Ciboulette", "quantity": 10.0, "unit": "g",
      "inventory_item_id": null, "is_missing": true, "lot_removed": false, "available_quantity": null,
      "optional": true, "substitute": "Persil séché" } ],
  "justification": "Les épinards périment demain", "rating": null, "rated_at": null,
  "missing_count": 1, "can_consume": true }
```

- `available_quantity` : ce qu'il reste **maintenant** dans le lot. Le stock peut avoir changé depuis l'enregistrement.
- `can_consume` : `true` si `/consume` réussirait maintenant. Le frontend s'en sert pour activer le bouton « J'ai préparé ce repas ».
- Si un lot lié est supprimé de l'inventaire, ou épuisé par une autre recette, son ingrédient devient manquant (`is_missing: true`) **et** `lot_removed: true` : la recette n'est plus consommable (`can_consume: false`, `/consume` → 409). À distinguer d'un ingrédient manquant dès le départ (`lot_removed: false`), qui est à acheter et ne bloque pas la consommation. Le frontend peut afficher « Œufs : lot épuisé depuis la proposition ».

`RecipeSummary` (liste) : `id`, `title`, `status`, `prep_minutes`, `created_at`, `consumed_at`, `ingredient_count`, `missing_count`.

### Consommation — `POST /recipes/{id}/consume` (sans corps)

```json
// 200
{ "recipe_id": "uuid", "consumed": [
  { "item_id": "uuid", "name": "Lait 2 %", "quantity": 300.0, "unit": "ml", "remaining": 1700.0 } ] }
```

| Erreur | Cas |
|---|---|
| 404 | Recette inexistante ou d'un autre utilisateur |
| 409 | Recette déjà consommée ou rejetée ; stock insuffisant ; lot lié supprimé ou épuisé depuis la proposition (`lot_removed`) |
| 422 | Unité de l'ingrédient ≠ unité du lot |

**Tout ou rien :** si une seule ligne échoue, aucun stock n'est modifié. Les ingrédients manquants dès le départ sont ignorés ; un lot disparu depuis la proposition bloque la consommation. Un lot qui tombe à 0 est supprimé de l'inventaire ; le mouvement reste dans l'historique.

### `POST /recipes/{id}/discard`

Passe la recette à `discarded`. 409 si elle n'est plus `proposed`.

## 5. Liste d'épicerie — membre 2 (avec le membre 4)

| Méthode | Endpoint | Description | Succès |
|---|---|---|---|
| GET | `/shopping-list` | Articles à acheter d'abord, puis les cochés. `?include_checked=false` = seulement ce qu'il reste | 200 `ShoppingItem[]` |
| POST | `/shopping-list` | Ajout manuel, avec fusion des doublons | 201 `ShoppingItem` |
| POST | `/shopping-list/from-recipe/{recipe_id}` | Ajoute ce qui manque pour une recette `proposed`, **une seule fois** par recette | 201 `{recipe_id, items}` |
| PATCH | `/shopping-list/{id}` | Cocher (`is_checked`), renommer, changer la quantité | 200 `ShoppingItem` |
| DELETE | `/shopping-list/{id}` | Retirer un article | 204 |
| DELETE | `/shopping-list/checked` | Retirer tous les articles cochés | 204 |
| POST | `/shopping-list/{id}/purchase` | Article acheté → nouvel aliment dans l'inventaire, retiré de la liste | 201 `InventoryItem` |

```json
// ShoppingItem
{ "id": "uuid", "name": "Lait 2 %", "quantity": 1500.0, "unit": "ml",
  "recipe_id": "uuid ou null", "is_checked": false, "created_at": "..." }
```

**Entrée de `POST /shopping-list`** : `{name, quantity?, unit?}`. `quantity` et `unit` vont ensemble : les deux, ou aucun (« Sel » sans quantité). Les unités sont converties comme pour l'inventaire.

**Fusion des doublons** : un seul article **non coché** par nom et par unité. Les majuscules et les espaces autour du nom sont ignorés, mais pas les accents. Ajouter « lait 500 ml » quand « Lait 1 l » est déjà à acheter donne « Lait 1500 ml ». Le même nom dans une autre unité (« Lait 2 unit ») reste un article séparé. Un article sans quantité n'est pas ajouté deux fois. La règle est garantie par la base elle-même (index uniques, migration 0003). Un `PATCH` qui créerait un doublon (renommer, ou décocher alors que le même article est déjà à acheter) répond **409 `duplicate`**.

**Depuis une recette** : le calcul utilise le stock **actuel**, pas celui du moment où la recette a été enregistrée.
- Ingrédient sans lot (`inventory_item_id: null`) : toute la quantité.
- Ingrédient lié à un lot : seulement le manque (demandé − en stock), les quantités étant additionnées si le lot sert deux fois.
- Lot disparu ou dans une autre unité : toute la quantité.

Les articles créés portent `recipe_id`. Un article déjà à acheter garde son `recipe_id` d'origine et voit seulement sa quantité augmenter. La réponse liste les articles créés ou augmentés (`items` vide si rien ne manquait).

| Erreur | Cas |
|---|---|
| 404 | Recette inexistante ou d'un autre utilisateur |
| 409 `already_added` | Les ingrédients de cette recette ont déjà été ajoutés (évite les quantités doublées après deux clics) |
| 409 `conflict` | Recette consommée ou rejetée |

La fonction de calcul (`shopping_needs` dans `app/services/shopping.py`) est pure. Le membre 4 peut l'utiliser pour afficher « il vous manque… » avant l'ajout.

**Achat** — corps optionnel `{quantity?, unit?, expiry_date?, category?, expiry_is_estimated?}` :
- Sans corps : l'aliment entre dans l'inventaire avec la quantité et l'unité de la liste.
- Avec `quantity` + `unit` : la quantité réellement achetée (ex. 2 l sur la liste, 1,89 l acheté).
- Article sans quantité dans la liste : `quantity` + `unit` obligatoires, sinon **422 `quantity_required`**.
- Tout se fait dans une transaction : l'aliment est créé **et** l'article est retiré, ou rien.

## 6. Santé

`GET /health` → `{"status": "ok"}` (sans authentification).

---

## 7. Propositions pour les autres modules (à confirmer avec les membres 3 et 4)

### `POST /ai/extract` — membre 3

`multipart/form-data`, champ `image` (JPEG/PNG/WebP, ≤ 5 Mo). Réponse proposée, **directement réutilisable** comme corps de `POST /inventory/batch` après confirmation :

```json
{ "items": [
  { "name": "Yogourt grec", "quantity": 750, "unit": "g", "category": "produits_laitiers",
    "expiry_date": "2026-12-02", "expiry_is_estimated": false, "source": "photo",
    "confidence": 0.82 } ],
  "warnings": ["Quantité illisible pour « pain »"] }
```

Le frontend retire `confidence` avant l'envoi à `/inventory/batch` (champ inconnu → 422), ou on l'ignore côté backend : **à décider ensemble**.

**Implémentation (membre 3, branche `feature/ai-extraction`)** — la route existe, avec `LLM_PROVIDER=fake` elle renvoie un reçu fictif de trois produits (dont un « à vérifier »), sans clé ni réseau.

- Authentification requise (jeton habituel). L'image est vérifiée sur son **contenu** (JPEG, PNG ou WebP), pas sur l'en-tête envoyé, puis traitée en mémoire et **jamais conservée**.
- Le service **ne devine pas** : une quantité, une unité ou une date illisible vaut `null` (le frontend affiche alors la ligne « à vérifier »), avec un avertissement dans `warnings`. `quantity`/`unit` sont déjà en unités canoniques (`g`, `ml`, `unit`).
- `expiry_date` n'est renseignée que si elle est imprimée sur l'emballage (`expiry_is_estimated: false`) ; sinon `null`. Sur l'écran de confirmation, le frontend **propose** alors aujourd'hui + `shelf_life_days` de la catégorie (`GET /categories`), marqué `expiry_is_estimated: true` ; l'utilisateur garde, corrige ou efface cette date avant l'envoi à `POST /inventory/batch`. Le backend n'invente jamais de date : il enregistre ce que l'utilisateur confirme.
- Au plus 50 produits (limite de `/inventory/batch`).

| Cas | Statut | `error.code` |
|---|---|---|
| Fichier absent | 422 | `validation_error` |
| Image de plus de 5 Mo | 400 | `image_too_large` |
| Ni JPEG, ni PNG, ni WebP | 400 | `invalid_image` |
| Sortie du modèle inutilisable | 422 | `extraction_failed` |
| Service de vision indisponible | 502 | `llm_unavailable` |

### Génération — `POST /recipes/generate`, `/recipes/target` et `/recipes/suggestion` (membres 2 et 4) — **implémenté**

Format de sortie du LLM, règles du validateur et boucle de régénération : voir [`generation.md`](generation.md).
Le fournisseur se choisit avec la variable `LLM_PROVIDER` (`fake` par défaut : aucun appel réseau). L'extraction (`/ai/extract`) a sa propre variable, `VISION_PROVIDER` (`fake` par défaut).

Le backend lit l'inventaire (trié par péremption) et le profil, lance la génération (1 appel + 2 régénérations
au plus), puis enregistre la recette acceptée **par le même chemin que `POST /recipes`** (revérification
complète dans une transaction).

**`POST /recipes/generate`** → `201`

```json
// Entrée (tous les champs sont facultatifs ; le corps aussi, depuis le 7 décembre)
{ "meal_type": "souper", "available_minutes": 30 }
// Sortie
{ "recipe": { /* Recipe, section 4 : id, status "proposed", ingredients… */ },
  "meal_type": "souper",
  "generation": { "provider": "fake", "prompt_version": "v2",
                  "attempts": [ { "attempt": 1, "raw_output": "{…}", "accepted": true, "errors": [] } ] } }
```

`meal_type` : `dejeuner` (matin), `diner` (midi), `souper` (soir), `collation`. Limite de temps appliquée :
min(`available_minutes`, `max_prep_minutes` du profil). Ensuite : `/recipes/{id}/consume` ou `/discard`.

**`POST /recipes/target`** → `200`

```json
// Entrée
{ "dish": "Pâtes à la crème", "available_minutes": 45 }   // dish : espaces retirés, puis 1 à 200 caractères
// Sortie
{ "complete": false, "recipe": null,
  "classification": { "available": [ … ], "missing_required": [ { "name": "Crème 35 %", "quantity": 200.0,
                      "unit": "ml", "inventory_item_id": null, "substitute": null } ], "missing_optional": [ … ] },
  "shopping_list": [ { "name": "Crème 35 %", "quantity": 200.0, "unit": "ml" } ],
  "generation": { … } }
```

- `complete: true` : rien d'obligatoire ne manque, la recette est enregistrée (`recipe`) ; ajout des
  manquants facultatifs à la liste : `POST /shopping-list/from-recipe/{recipe.id}`.
- `complete: false` : **rien n'est enregistré** ; `shopping_list` est à afficher, l'ajout se fait article par
  article (`POST /shopping-list`).

**`POST /recipes/suggestion`** → `201` (membre 4)

Comme `/generate`, mais le type de repas n'est pas demandé : il est déduit de l'heure locale
(fuseau `APP_TIMEZONE`, America/Toronto par défaut). Plages horaires et choix de POST : voir
[`generation.md`](generation.md#suggestion-selon-lheure-suggestionpy) (proposition à valider par l'équipe).

```json
// Entrée (facultative, corps vide accepté)
{ "available_minutes": 30 }
// Sortie : celle de /generate, avec meal_type = type déduit de l'heure
{ "recipe": { … }, "meal_type": "dejeuner", "generation": { … } }
```

Mêmes erreurs que `/generate`. Journal : `mode = 'suggestion'`, et `request` contient le `meal_type` déduit.

**Erreurs** (format commun) :

| HTTP | `code` | `details` |
|---|---|---|
| 422 | `generation_failed` | `errors` (dernière tentative) et `generation` (toutes les tentatives) |
| 502 | `llm_unavailable` | `generation` (la dernière tentative a `raw_output: null`) |
| 422 | `invalid_recipe` | Stock modifié pendant la génération : recette refusée à l'enregistrement |
| 422 | `empty_inventory` | `/generate` et `/suggestion` : aucun aliment non périmé en stock. Le LLM n'est pas appelé, rien n'est journalisé. `/target` reste possible (tout y est à acheter) |

**Journal des générations (livrable 7)** — chaque appel à `/generate` ou `/target`, réussi ou non, est
enregistré avec toutes ses tentatives (tables `generation_runs` / `generation_attempts`, migration 0005).
`generation.log_id` (dans la réponse, ou dans `details.generation` d'une erreur) donne l'entrée ; il vaut `null`
si l'écriture du journal a échoué (la génération, elle, n'échoue pas pour autant).

| Route | Réponse |
|---|---|
| `GET /generations?limit=20` (1 à 100) | Demandes de l'utilisateur, plus récentes d'abord : `id`, `mode`, `request`, `provider`, `prompt_version`, `outcome`, `recipe_id`, `final_errors`, `attempt_count`, `cost_usd` (coût estimé de toutes les tentatives, null en mode simulé), `created_at` |
| `GET /generations/{id}` | Même chose + `attempts` (`attempt`, `raw_output`, `accepted`, `errors`, `input_tokens`, `output_tokens`, `cost_usd`) ; `404 not_found` si l'entrée n'existe pas ou appartient à un autre utilisateur |

`outcome` : `accepted`, `rejected` (aucune tentative valide), `llm_unavailable`, `save_failed` (recette valide,
mais refusée à l'enregistrement). Le journal est en ajout seul : aucune route ne le modifie ni ne le supprime.

## Décisions d'équipe (24 novembre)

| Question | Décision | Conséquence |
|---|---|---|
| Framework du frontend Python | **Streamlit** | Les jetons sont gardés dans `st.session_state`, côté serveur |
| Catégories : texte libre ou liste fermée | **Liste fermée** | Section 3 bis, migration 0004 |
| Seuil « bientôt périmé » | **3 jours** | Déjà la valeur par défaut (`EXPIRING_SOON_DAYS=3`) |
| `confidence` de l'extraction : accepté par `/inventory/batch` ou retiré par le frontend | **À décider** | Aujourd'hui, `/inventory/batch` refuse les champs inconnus (422) |
