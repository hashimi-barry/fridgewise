# Contrat de génération pour le frontend

Pour Issa (`tidia224`, membre 1), par le membre 4. Trois routes : `/recipes/generate`,
`/recipes/target`, `/recipes/suggestion`.

> **État.** `/generate` et `/target` sont sur `develop`. `/suggestion` est dans la **PR #21**, pas
> encore fusionnée. Les exemples ont été capturés sur le vrai backend (commit `1047250`,
> PostgreSQL 16, compte démo) ; seuls les `raw_output` sont raccourcis (`…`). Règles internes du
> module : [`generation.md`](generation.md). Contrat général : [`api-contracts.md`](api-contracts.md).

## 1. L'essentiel

| | `/generate` | `/target` | `/suggestion` |
|---|---|---|---|
| Écran | Repas sur demande | Plat ciblé | Tableau de bord |
| Méthode | `POST` | `POST` | `POST` |
| Corps | **obligatoire** (`{}` au minimum) | obligatoire (`dish`) | facultatif |
| Succès | `201` | `200` | `201` |
| Enregistre une recette | toujours | seulement si `complete: true` | toujours |
| Type de repas | choisi par l'utilisateur, ou absent | jamais envoyé | déduit de l'heure par le backend |

À retenir :

1. **Chaque appel réussi à `/generate` ou `/suggestion` crée une recette**, comme un `/target`
   complet. Streamlit réexécute la page à chaque interaction : n'appeler que sur un clic (ou une fois
   par session) et garder la réponse dans `st.session_state`.
2. **Ne jamais relancer l'appel automatiquement** après un délai dépassé ou une coupure : la recette a
   pu être enregistrée. Voir section 6.
3. Ne pas recalculer `complete`, le classement ou les manquants : le backend les a vérifiés.
4. Les textes viennent du LLM : toujours les afficher avec `escape_md`.
5. Ne pas afficher `generation.attempts` à l'utilisateur (trace technique).

Commun aux trois : préfixe `/api/v1`, en-tête `Authorization: Bearer <access_token>`, et les champs
inconnus sont refusés (422).

## 2. Objets partagés

### `Recipe`

Le même objet que `GET /recipes/{id}`, donc le modèle `Recipe` actuel du frontend
(`contracts/recipes.py`) convient.

| Champ | Type | Sens |
|---|---|---|
| `id` | uuid | Pour `/consume`, `/discard`, `/shopping-list/from-recipe` |
| `title` | texte | |
| `servings` | entier ou null | Taille du foyer du profil |
| `prep_minutes` | entier ou null | |
| `instructions` | liste de textes | Étapes |
| `status` | `proposed`, `consumed`, `discarded` | `proposed` à la création |
| `created_at`, `consumed_at` | horodatage (`consumed_at` null au départ) | |
| `ingredients[]` | voir ci-dessous | |
| `missing_count` | entier | Nombre d'ingrédients sans lot |
| `can_consume` | booléen | `/consume` réussirait maintenant (les manquants sont ignorés) |

`ingredients[]` : `id`, `position`, `name`, `quantity`, `unit` (`g`, `ml`, `unit`),
`inventory_item_id` (null si manquant), `is_missing`, `available_quantity` (stock actuel du lot, null si
manquant).

**Dans une recette enregistrée par ces trois routes, au moment où elle est créée, un ingrédient
`is_missing: true` est toujours facultatif** : un obligatoire manquant est refusé par `/generate` et
`/suggestion`, et un `/target` incomplet n'est pas enregistré.

**Ce n'est plus vrai ensuite.** Si un lot est supprimé, ou épuisé par une autre recette, l'ingrédient
devient `is_missing: true` et `can_consume` **reste `true`** (écart B10). Garder la liste des manquants
d'origine avec la réponse de génération, et la comparer à celle de `GET /recipes/{id}`.

### `generation`

| Champ | Type | Usage |
|---|---|---|
| `provider` | `fake` ou `real` | Peut servir à afficher « simulation » en démo |
| `prompt_version` | texte (`v2`) | Trace |
| `attempts[]` | `attempt` (1 à 3), `raw_output` (null si le LLM n'a pas répondu), `accepted`, `errors[]` (`field`, `code`, `message`) | Trace, à ne pas afficher |
| `log_id` | uuid ou null | Entrée de `GET /generations/{id}` ; null si l'écriture du journal a échoué (pas une erreur) |

### `meal_type`

`dejeuner` (matin), `diner` (midi), `souper` (soir), `collation`. Sans accent dans l'API ; afficher
« Déjeuner », « Dîner », « Souper », « Collation ».

### `available_minutes`

Entier de 1 à 1440, facultatif dans les trois routes. Limite appliquée : le plus petit de
`available_minutes` et de `max_prep_minutes` du profil ; aucune si les deux sont absents. Demander plus
que le profil ne l'élargit donc pas.

## 3. `POST /api/v1/recipes/generate` — Repas sur demande

**Requête** (tout est facultatif, mais **le corps est obligatoire** : envoyer `{}`, sinon `422`).

```json
{ "meal_type": "souper", "available_minutes": 30 }
```

**Réponse `201`** (ici avec un ingrédient facultatif manquant) :

```json
{
  "recipe": {
    "id": "6ee66f1b-ef36-4207-a58c-e3a3fe945cae",
    "title": "Omelette aux épinards",
    "servings": 2,
    "prep_minutes": 20,
    "instructions": ["Couper les légumes.", "Cuire 10 minutes."],
    "status": "proposed",
    "created_at": "2026-12-01T17:02:25.780391Z",
    "consumed_at": null,
    "ingredients": [
      { "id": "16a2f14b-f117-4f87-abaa-2fb451b42521", "position": 0, "name": "Épinards",
        "quantity": 150.0, "unit": "g", "inventory_item_id": "af063e1b-b200-4602-b520-10891697abf7",
        "is_missing": false, "available_quantity": 200.0 },
      { "id": "cd5dbbd5-b480-4619-8dff-83ee77aa0aae", "position": 1, "name": "Oeufs",
        "quantity": 4.0, "unit": "unit", "inventory_item_id": "9a2ce1e2-811a-4f72-ac0f-3ceab4eafe27",
        "is_missing": false, "available_quantity": 6.0 },
      { "id": "27771caa-42ae-4c26-b649-779f6ac325ee", "position": 2, "name": "Ciboulette",
        "quantity": 5.0, "unit": "g", "inventory_item_id": null,
        "is_missing": true, "available_quantity": null }
    ],
    "missing_count": 1,
    "can_consume": true
  },
  "meal_type": "souper",
  "generation": {
    "provider": "fake",
    "prompt_version": "v2",
    "attempts": [
      { "attempt": 1, "raw_output": "{\"titre\": \"Omelette aux épinards\", …}", "accepted": true, "errors": [] }
    ],
    "log_id": "af1a5d40-e39c-42a5-8a11-f160c7e08665"
  }
}
```

`meal_type` de la réponse répète celui de la **requête** : `null` s'il n'a pas été envoyé, même si la
recette a un type. Ne pas s'en servir pour un titre dans ce cas.

## 4. `POST /api/v1/recipes/target` — Plat ciblé

**Requête.** `dish` : 1 à 200 caractères. `meal_type` est refusé (422).

```json
{ "dish": "Pâtes à la crème", "available_minutes": 30 }
```

**Réponse `200`, un obligatoire manque** (`complete: false`) : **rien n'est enregistré**, `recipe` est
`null`. Il n'y a ni titre, ni étapes, ni `id`.

```json
{
  "complete": false,
  "recipe": null,
  "classification": {
    "available": [
      { "name": "Pâtes penne", "quantity": 200.0, "unit": "g",
        "inventory_item_id": "bdbef167-9985-48fe-872d-ffb8ed5f6375", "substitute": null }
    ],
    "missing_required": [
      { "name": "Crème 35 %", "quantity": 200.0, "unit": "ml", "inventory_item_id": null, "substitute": null }
    ],
    "missing_optional": [
      { "name": "Basilic", "quantity": 5.0, "unit": "g", "inventory_item_id": null, "substitute": "Persil séché" }
    ]
  },
  "shopping_list": [
    { "name": "Crème 35 %", "quantity": 200.0, "unit": "ml" },
    { "name": "Basilic", "quantity": 5.0, "unit": "g" }
  ],
  "generation": {
    "provider": "fake",
    "prompt_version": "v2",
    "attempts": [
      { "attempt": 1, "raw_output": "{\"titre\": \"Pâtes à la crème\", …}", "accepted": true, "errors": [] }
    ],
    "log_id": "1f08ace0-b457-4d26-a7b0-5a94f60cc40e"
  }
}
```

**Réponse `200`, rien d'obligatoire ne manque** (`complete: true`) : la recette est enregistrée. Des
facultatifs peuvent manquer.

```json
{
  "complete": true,
  "recipe": {
    "id": "22a48e2d-eb06-4797-8d38-42494d0b74fc",
    "title": "Pâtes au cheddar",
    "servings": 2,
    "prep_minutes": 20,
    "instructions": ["Couper les légumes.", "Cuire 10 minutes."],
    "status": "proposed",
    "created_at": "2026-12-01T17:02:26.163610Z",
    "consumed_at": null,
    "ingredients": [
      { "id": "46d52391-7f80-4ed5-b360-90412edff47a", "position": 0, "name": "Pâtes penne",
        "quantity": 200.0, "unit": "g", "inventory_item_id": "bdbef167-9985-48fe-872d-ffb8ed5f6375",
        "is_missing": false, "available_quantity": 500.0 },
      { "id": "de62cabd-ee12-461e-b6cb-30687962f2eb", "position": 1, "name": "Fromage cheddar",
        "quantity": 80.0, "unit": "g", "inventory_item_id": "4e6ebf81-a0ca-429b-a0ce-0a43d35cc850",
        "is_missing": false, "available_quantity": 250.0 },
      { "id": "37a341f9-07fc-4998-8f13-74f2b640b61c", "position": 2, "name": "Basilic",
        "quantity": 5.0, "unit": "g", "inventory_item_id": null,
        "is_missing": true, "available_quantity": null }
    ],
    "missing_count": 1,
    "can_consume": true
  },
  "classification": {
    "available": [
      { "name": "Pâtes penne", "quantity": 200.0, "unit": "g",
        "inventory_item_id": "bdbef167-9985-48fe-872d-ffb8ed5f6375", "substitute": null },
      { "name": "Fromage cheddar", "quantity": 80.0, "unit": "g",
        "inventory_item_id": "4e6ebf81-a0ca-429b-a0ce-0a43d35cc850", "substitute": null }
    ],
    "missing_required": [],
    "missing_optional": [
      { "name": "Basilic", "quantity": 5.0, "unit": "g", "inventory_item_id": null, "substitute": "Persil séché" }
    ]
  },
  "shopping_list": [ { "name": "Basilic", "quantity": 5.0, "unit": "g" } ],
  "generation": {
    "provider": "fake",
    "prompt_version": "v2",
    "attempts": [
      { "attempt": 1, "raw_output": "{\"titre\": \"Pâtes au cheddar\", …}", "accepted": true, "errors": [] }
    ],
    "log_id": "e84492b5-df53-45ce-838b-db84d6181892"
  }
}
```

- `substitute` est un **texte conseillé**, sans lot lié : il n'est pas garanti en stock et `/consume` ne
  le décompte pas.
- `shopping_list` contient les obligatoires **et** les facultatifs. C'est un affichage : rien n'est ajouté.

## 5. `POST /api/v1/recipes/suggestion` — Tableau de bord

**Requête.** Corps vide accepté. `meal_type` est refusé (422).

```json
{ "available_minutes": 30 }
```

**Réponse `201`** : exactement celle de `/generate`, avec `meal_type` = type déduit de l'heure
(jamais null). Seule différence :

```json
{ "meal_type": "dejeuner" }
```

| Heure locale (`APP_TIMEZONE`, America/Toronto) | `meal_type` |
|---|---|
| 5 h à 10 h 59 | `dejeuner` |
| 11 h à 14 h 59 | `diner` |
| 17 h à 20 h 59 | `souper` |
| le reste | `collation` |

Plages **à valider par l'équipe** : ne pas les recopier dans le frontend, utiliser le `meal_type` reçu.
`GET /recipes/suggestion` n'existe pas (422, lu comme un identifiant de recette).

## 6. Erreurs (communes aux trois routes)

Format : `{"error": {"code", "message", "details"}}`. Afficher `message`, décider avec `code`.

| HTTP | `code` | Cause | Forme de `details` | Écran |
|---|---|---|---|---|
| 401 | `token_expired` | Jeton expiré | null | Géré par `HttpApi` (rafraîchit puis rejoue ; sans risque, rien n'avait été exécuté) |
| 401 | `unauthenticated` | Jeton absent ou invalide | null | Retour à la connexion |
| 422 | `validation_error` | Corps invalide | **liste** `{field, message}` (messages en anglais) | Valider avant l'envoi ; message générique |
| 422 | `generation_failed` | Aucune des 3 tentatives valide (aussi : inventaire vide) | **objet** `{errors, generation}` | Message, bouton « Réessayer » manuel, lien vers l'inventaire |
| 422 | `invalid_recipe` | Stock modifié pendant la génération | **liste** `{field, code, message}` | « Votre inventaire a changé », bouton « Réessayer » |
| 502 | `llm_unavailable` | Le LLM ne répond pas | **objet** `{generation}` | Message, bouton « Réessayer » |
| 500 / 503 | `internal_error`, `database_error`, `database_unavailable` | Panne du serveur ou de la base | null | Message générique |

Dans tous les cas d'erreur **reçue** ci-dessus, la génération n'a pas renvoyé de recette à afficher.

**Cas à part : délai dépassé** (`timeout` côté client, `read=90 s`) ou coupure (`network_error`). Le
backend peut avoir fini et enregistré une recette : proposer de vérifier les recettes proposées
(`GET /recipes?status=proposed`) avant un nouvel essai. Une génération peut faire jusqu'à 3 appels au
LLM, donc durer longtemps avec un vrai fournisseur (aucun n'est branché pour l'instant).

`generation_failed` (`raw_output` raccourci, tentatives 2 et 3 omises) :

```json
{
  "error": {
    "code": "generation_failed",
    "message": "Aucune recette valide n'a pu être générée avec votre inventaire",
    "details": {
      "errors": [
        { "field": "ingredients.0.quantite", "code": "insufficient_stock",
          "message": "« Oeufs » : 99.00 unit demandés, 2.00 disponibles" }
      ],
      "generation": {
        "provider": "fake",
        "prompt_version": "v2",
        "attempts": [
          { "attempt": 1, "raw_output": "{\"titre\": \"X\", …}", "accepted": false,
            "errors": [
              { "field": "ingredients.0.quantite", "code": "insufficient_stock",
                "message": "« Oeufs » : 99.00 unit demandés, 2.00 disponibles" }
            ] }
        ],
        "log_id": "4771091b-7893-4059-b548-4158d86647be"
      }
    }
  }
}
```

`details.errors` décrit les fautes du **LLM** : à ne pas montrer comme des erreurs de l'utilisateur.

`llm_unavailable` :

```json
{
  "error": {
    "code": "llm_unavailable",
    "message": "Le service de génération ne répond pas, réessayez plus tard",
    "details": {
      "generation": {
        "provider": "fake",
        "prompt_version": "v2",
        "attempts": [
          { "attempt": 1, "raw_output": null, "accepted": false,
            "errors": [ { "field": "recette", "code": "llm_unavailable", "message": "panne" } ] }
        ],
        "log_id": "339b161f-2724-448b-a421-f70eea5ac32b"
      }
    }
  }
}
```

`validation_error` :

```json
{ "error": { "code": "validation_error", "message": "Données invalides",
             "details": [ { "field": "meal_type",
                            "message": "Input should be 'dejeuner', 'diner', 'souper' or 'collation'" } ] } }
```

## 7. Ce que chaque écran doit faire

### Repas sur demande (`meal_on_demand.py`)

1. Formulaire (`st.form`) : type de repas (4 choix, plus « Peu importe » = champ non envoyé), temps
   disponible (facultatif, 1 à 1440). On peut préremplir le temps avec `max_prep_minutes` du profil.
2. Au clic seulement : `POST /generate`, avec un indicateur d'attente et le bouton désactivé.
3. `201` : garder `recipe.id` dans `st.session_state`, ouvrir l'écran Recette.
4. Erreur : message ; garder le formulaire rempli.

### Plat ciblé (`target_dish.py`)

1. Champ du plat : retirer les espaces, refuser le vide **avant** l'envoi, 200 caractères maximum ; temps
   facultatif.
2. Au clic : `POST /target`. Afficher les trois listes de `classification`, avec `substitute` s'il existe.
3. `complete: false` :
   - pas de recette à afficher : dire ce qui manque (`missing_required`) ;
   - « Ajouter les manquants à la liste » : un `POST /shopping-list` par ligne de `shopping_list`
     (mêmes champs `name`, `quantity`, `unit`) ; laisser l'utilisateur décocher les facultatifs ;
   - désactiver le bouton après l'ajout : un second envoi **additionnerait** les quantités ;
   - si un ajout échoue au milieu, ne renvoyer que les lignes restantes.
4. `complete: true` :
   - lien vers l'écran Recette (`recipe.id`) ;
   - s'il manque des facultatifs, `POST /shopping-list/from-recipe/{recipe.id}` (une seule fois :
     ensuite `409 already_added`), **pas** d'ajout ligne par ligne.

### Suggestion (`dashboard.py`)

1. Dans un fragment isolé : une panne ne doit pas masquer le reste du tableau de bord.
2. **Jamais d'appel à chaque exécution** : chaque appel enregistre une recette et une entrée de journal.
   Proposition : bouton « Que manger maintenant ? », ou un seul appel par session, réponse gardée dans
   `st.session_state`. Vider cette réponse à la déconnexion.
3. Titre d'après le `meal_type` reçu ; lien vers l'écran Recette.
4. « Autre suggestion » : nouveau `POST`, puis, s'il réussit, `POST /recipes/{ancien id}/discard` pour ne
   pas accumuler de recettes proposées. Un `409` (déjà consommée ou rejetée) s'ignore.
5. Erreur : « Suggestion indisponible » et bouton « Réessayer ».
6. « À consommer en priorité » : `GET /inventory`. Un aliment `expiry_status: unknown` (sans date)
   n'est **pas** urgent.

### Recette (`recipe.py`)

1. Toujours recharger avec `GET /recipes/{id}` : le stock a pu changer depuis la génération. Si un
   ingrédient est devenu manquant depuis, avertir avant « J'ai préparé ce repas » (écart B10).
2. « J'ai préparé ce repas » : désactivé si `can_consume` est faux ; confirmation, puis
   `POST /recipes/{id}/consume`. Réponse `{recipe_id, consumed: [{item_id, name, quantity, unit, remaining}]}`.
   `409 conflict` : stock insuffisant ou recette déjà consommée ; recharger. Les ingrédients manquants
   ne sont pas décomptés : la confirmation ne doit annoncer que ceux qui ont un lot.
3. « Non merci » : `POST /recipes/{id}/discard`, seulement si `status` est `proposed`.
4. Manquants : `POST /shopping-list/from-recipe/{id}`, seulement si `status` est `proposed` et avant
   `/consume`. `items` peut être vide : rien ne manquait.

## 8. Écarts constatés

Vérifiés le 1er décembre ; aucun fichier du frontend n'a été modifié.

### À corriger dans le frontend (membre 1)

| # | Où | Écart |
|---|---|---|
| F1 | `navigation.py:80` | Tableau de bord : `/generate (à définir)` → `POST /api/v1/recipes/suggestion` |
| F2 | `navigation.py:120` | Repas sur demande : `/generate` est défini, retirer « (membre 4, à définir) » |
| F3 | `navigation.py:129` | Plat ciblé : `/generate` → `POST /api/v1/recipes/target`, plus `POST /shopping-list` et `/shopping-list/from-recipe/{id}` |
| F4 | `target_dish.py`, `recipe.py`, `meal_on_demand.py`, `dashboard.py` | Écrans encore vides (`placeholder`), donc pas d'erreur d'appel, mais rien n'est branché |
| F5 | `dashboard.py` | Le texte cite « déjeuner, dîner, collation » : il manque **souper** |
| F6 | `api/base.py`, `api/http.py`, `api/mock.py` | Aucune méthode pour les trois routes ; aucun modèle pour `generation`, `classification`, `shopping_list` |
| F7 | `tests/contract/openapi.json` | Les trois routes sont absentes : lancer `python frontend/scripts/update_openapi_snapshot.py` (après la fusion de la PR #21 pour `/suggestion`) |
| F8 | `api/errors.py` (`from_payload`) | Ne lit `details` que si c'est une **liste** : pour `generation_failed` et `llm_unavailable` (objet), `details` est vide. `code` et `message` sont bons, donc suffisant pour l'affichage ; à savoir si l'on veut `log_id` |
| F9 | `api/errors.py` (`retryable`) | Vrai pour `timeout` et `network_error` : sans danger pour un `GET`, mais ici un nouvel essai peut **créer une deuxième recette**. Faux pour `generation_failed`, qu'on peut pourtant retenter à la main |
| F10 | `components.py` (`show_api_error`) | Affiche les 5 premiers `details` : pour `validation_error`, ce sont des messages en anglais. Valider avant l'envoi |
| F11 | `PLAN.md`, pièce 9 | « Recette verrouillée tant qu'un obligatoire manque » : dans ce cas il n'y a **aucune** recette à verrouiller (`recipe: null`) |

### À décider ou à faire côté backend (membres 2 et 4)

| # | Écart | Conséquence pour l'interface |
|---|---|---|
| B1 | `justification` absente de `Recipe` | « Pourquoi cette recette ? » impossible sur l'écran Recette. Elle n'existe que dans `raw_output` (JSON du LLM, parfois entouré d'un bloc Markdown) : **ne pas l'analyser**, attendre que l'API l'expose |
| B2 | `statut` et `substitut` absents de `Recipe` | Le statut se déduit (section 2). Le substitut n'est disponible que dans la réponse de `/target`, perdu ensuite |
| B3 | Pas de route pour la note de 1 à 5 | Ne pas livrer cette partie de l'écran |
| B4 | `/target` accepte un `dish` fait d'espaces (`"   "` → 200, recette quelconque enregistrée) | Contrôler avant l'envoi |
| B5 | Avec `LLM_PROVIDER=fake`, un `/target` réussi répond **toujours** `complete: true`, avec 3 aliments du stock sans rapport avec le plat | Impossible de voir `complete: false` en local : utiliser l'exemple de la section 4 dans `mock.py` |
| B6 | Inventaire vide : `generation_failed` (422), sans code particulier | Vérifier `GET /inventory` avant d'appeler si l'on veut un message précis |
| B7 | `from-recipe` et `shopping_list` incluent les facultatifs | Décision d'équipe en attente ; d'ici là, l'écran Plat ciblé peut laisser décocher (cas `complete: false`) |
| B8 | `/generate` exige un corps, `/suggestion` non | Envoyer `{}` à `/generate` |
| B9 | Plages horaires de `/suggestion` non validées | Utiliser le `meal_type` reçu |
| B10 | Lot supprimé ou épuisé : `recipe_ingredients.inventory_item_id` passe à null (`on delete set null`), l'ingrédient obligatoire devient « manquant » et `can_consume` reste `true` ; `/consume` réussit sans lui | Vérifié sur PostgreSQL (omelette dont le lot d'oeufs est supprimé : `/consume` répond 200). Avertir si la liste des manquants a changé |
