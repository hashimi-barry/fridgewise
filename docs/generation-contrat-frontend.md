# Contrat de génération pour le frontend

Pour Issa (`tidia224`, membre 1), par le membre 4. Trois routes : `/recipes/generate`,
`/recipes/target`, `/recipes/suggestion`.

> **État (5 décembre).** Les trois routes sont sur `develop`, et le client réel est branché sur
> **Claude Haiku 5.5** (`LLM_PROVIDER=real`). Les exemples ont été capturés le 1er décembre sur le
> vrai backend (commit `1047250`, PostgreSQL 16, compte démo, `LLM_PROVIDER=fake`) ; seuls les
> `raw_output` sont raccourcis (`…`). Ils ne montrent pas les champs ajoutés depuis (section 2), et
> leur `shopping_list` a été corrigée à la main (facultatifs exclus). Règles internes du module :
> [`generation.md`](generation.md). Contrat général : [`api-contracts.md`](api-contracts.md).

## 1. L'essentiel

| | `/generate` | `/target` | `/suggestion` |
|---|---|---|---|
| Écran | Repas sur demande | Plat ciblé | Tableau de bord |
| Méthode | `POST` | `POST` | `POST` |
| Corps | facultatif (B8 réglé le 7 décembre) | obligatoire (`dish`) | facultatif |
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

Le même objet que `GET /recipes/{id}`. Le modèle `Recipe` du frontend (`contracts/recipes.py`)
ignore les champs qu'il ne connaît pas : il lit la réponse sans erreur, mais il lui manque
`justification`, `rating`, `rated_at`, `optional`, `substitute` et `lot_removed` (écart F6).

| Champ | Type | Sens |
|---|---|---|
| `id` | uuid | Pour `/consume`, `/discard`, `/shopping-list/from-recipe` |
| `title` | texte | |
| `servings` | entier ou null | Taille du foyer du profil |
| `prep_minutes` | entier ou null | |
| `instructions` | liste de textes | Étapes |
| `status` | `proposed`, `consumed`, `discarded` | `proposed` à la création |
| `created_at`, `consumed_at` | horodatage (`consumed_at` null au départ) | |
| `justification` | texte ou null | « Pourquoi cette recette ? », écrite par le LLM (null pour une recette ancienne) |
| `rating`, `rated_at` | entier de 1 à 5 ou null ; horodatage ou null | Note de l'utilisateur (`PUT /recipes/{id}/rating`) |
| `ingredients[]` | voir ci-dessous | |
| `missing_count` | entier | Nombre d'ingrédients sans lot |
| `can_consume` | booléen | `/consume` réussirait maintenant (les facultatifs manquants sont ignorés) |

`ingredients[]` : `id`, `position`, `name`, `quantity`, `unit` (`g`, `ml`, `unit`),
`inventory_item_id` (null si manquant), `is_missing`, `available_quantity` (stock actuel du lot, null si
manquant), `optional` (vrai = facultatif), `substitute` (remplacement conseillé, texte ou null),
`lot_removed` (voir ci-dessous).

Au moment où une recette est créée par ces trois routes, un ingrédient `is_missing: true` est
toujours `optional: true` : un obligatoire manquant est refusé par `/generate` et `/suggestion`, et
un `/target` incomplet n'est pas enregistré.

**Lot disparu depuis.** Si un lot est supprimé, ou épuisé par une autre recette, l'ingrédient passe
à `is_missing: true` **et** `lot_removed: true`, et `can_consume` devient `false` : `/consume` répond
`409 conflict`. L'écran Recette affiche alors quel ingrédient a disparu.

**Note.** `PUT /recipes/{id}/rating` avec `{"rating": 4}` (1 à 5) ; `{"rating": null}` efface la note.
Réponse : la `Recipe` à jour. `409 conflict` si la recette a été rejetée.

### `generation`

| Champ | Type | Usage |
|---|---|---|
| `provider` | `fake`, ou `anthropic/<modèle>` (ex. `anthropic/claude-haiku-5-5`), 40 caractères au plus | Afficher « simulation » si `fake` |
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

**Requête** (tout est facultatif, le corps aussi depuis le 7 décembre ; `{}` reste accepté).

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
    { "name": "Crème 35 %", "quantity": 200.0, "unit": "ml" }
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
  "shopping_list": [],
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
- `shopping_list` ne contient que les **obligatoires** manquants : les facultatifs n'y sont jamais
  (décision d'équipe du 2 décembre), donc elle est vide quand `complete` vaut `true`. C'est un
  affichage : rien n'est ajouté.
- Avec `LLM_PROVIDER=fake`, le LLM de développement construit maintenant une recette crédible pour le
  plat demandé, avec des obligatoires manquants si le stock ne les a pas : `complete: false` se voit
  en local (demander un plat dont le stock n'a pas les ingrédients principaux).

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
| 422 | `generation_failed` | Aucune des 3 tentatives valide | **objet** `{errors, generation}` | Message, bouton « Réessayer » manuel, lien vers l'inventaire |
| 422 | `empty_inventory` | `/generate`, `/suggestion` : aucun aliment non périmé ; le LLM n'est pas appelé | `null` | Message, lien vers l'inventaire |
| 422 | `invalid_recipe` | Stock modifié pendant la génération | **liste** `{field, code, message}` | « Votre inventaire a changé », bouton « Réessayer » |
| 502 | `llm_unavailable` | Le LLM ne répond pas | **objet** `{generation}` | Message, bouton « Réessayer » |
| 500 / 503 | `internal_error`, `database_error`, `database_unavailable` | Panne du serveur ou de la base | null | Message générique |

Dans tous les cas d'erreur **reçue** ci-dessus, la génération n'a pas renvoyé de recette à afficher.

**Cas à part : délai dépassé** (`timeout` côté client, `read=90 s`) ou coupure (`network_error`). Le
backend peut avoir fini et enregistré une recette : proposer de vérifier les recettes proposées
(`GET /recipes?status=proposed`) avant un nouvel essai. Avec Claude Haiku 5.5, une tentative prend
environ 7 s (9,5 s pour 95 % des cas, mesuré sur 80 générations le 5 décembre) ; une génération peut
en faire jusqu'à 3. Le délai de 90 s du client suffit donc en temps normal.

Parmi les codes que `details.errors` peut contenir : `expired_item` (le LLM a utilisé un lot
périmé ; il est refusé, puis le LLM recommence).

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
     (mêmes champs `name`, `quantity`, `unit`) ; on peut laisser décocher une ligne ;
   - désactiver le bouton après l'ajout : un second envoi **additionnerait** les quantités ;
   - si un ajout échoue au milieu, ne renvoyer que les lignes restantes.
4. `complete: true` :
   - lien vers l'écran Recette (`recipe.id`) ;
   - rien à ajouter à la liste : `shopping_list` est vide, et `from-recipe` n'ajoute jamais les
     facultatifs. Afficher leurs substituts (`missing_optional[].substitute`).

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

1. Toujours recharger avec `GET /recipes/{id}` : le stock a pu changer depuis la génération. Un
   ingrédient `lot_removed: true` a disparu du stock : le signaler (la recette n'est plus consommable).
2. Afficher `justification` (« Pourquoi cette recette ? ») si elle existe, et pour chaque ingrédient
   s'il est facultatif (`optional`) avec son `substitute`.
3. « J'ai préparé ce repas » : désactivé si `can_consume` est faux ; confirmation, puis
   `POST /recipes/{id}/consume`. Réponse `{recipe_id, consumed: [{item_id, name, quantity, unit, remaining}]}`.
   `409 conflict` : stock insuffisant, lot disparu ou recette déjà consommée ; recharger. Les
   facultatifs manquants ne sont pas décomptés : la confirmation n'annonce que ceux qui ont un lot.
4. « Non merci » : `POST /recipes/{id}/discard`, seulement si `status` est `proposed`.
5. Manquants : `POST /shopping-list/from-recipe/{id}`, seulement si `status` est `proposed` et avant
   `/consume`. N'ajoute que les obligatoires (un lot disparu compris) ; `items` peut être vide.
6. Note de 1 à 5 : `PUT /recipes/{id}/rating` (section 2), sur une recette proposée ou consommée.

## 8. Écarts restants

Vérifiés le 5 décembre sur `develop`. Les écarts réglés depuis le 1er décembre ont été retirés ; les
numéros des autres sont conservés.

### À corriger dans le frontend (membre 1)

| # | Où | Écart |
|---|---|---|
| F1 | `navigation.py:83`, `views/dashboard.py` | `/suggestion` est sur `develop` (PR #21 fusionnée) : retirer « (PR #21, en attente) ». La carte du tableau de bord annonce encore « La suggestion automatique arrive bientôt » : rien n'est branché |
| F5 | `fridgewise_ui/dashboard.py` (`meal_moment`) | Les plages horaires recopient celles du backend, avec un écart : de 14 h à 14 h 59, le frontend dit « collation », `/suggestion` dit `diner`. Pour la suggestion, afficher le `meal_type` reçu (B9) |
| F6 | `api/base.py`, `api/http.py`, `api/mock.py`, `contracts/recipes.py` | Pas de méthode pour `POST /recipes/suggestion` ni `PUT /recipes/{id}/rating`. Le modèle `Recipe` n'a pas `justification`, `rating`, `rated_at`, ni, pour les ingrédients, `optional`, `substitute`, `lot_removed` (section 2) |
| F7 | `tests/contract/openapi.json` | Instantané ancien : `/recipes/suggestion` et `/recipes/{recipe_id}/rating` absents, ainsi que les nouveaux champs. Lancer `python frontend/scripts/update_openapi_snapshot.py` |
| F8 | `api/errors.py` (`from_payload`) | Ne lit `details` que si c'est une **liste** : pour `generation_failed` et `llm_unavailable` (objet), `details` est vide. `code` et `message` sont bons, donc suffisant pour l'affichage ; à savoir si l'on veut `log_id` |
| F9 | `api/errors.py` (`retryable`), `components.py` (`show_api_error`) | Vrai pour `timeout` et `network_error` : après une génération, l'écran affiche « Vous pouvez réessayer dans un instant », puis le conseil de vérifier d'abord les recettes proposées. Les deux messages se contredisent, et un nouvel essai peut **créer une deuxième recette** |
| F12 | `views/recipe.py` | La docstring dit encore « en attente du backend (B1 à B3) » : la justification, les facultatifs avec substitut et la note sont disponibles. Afficher aussi `lot_removed` (section 7, écran Recette) |
| F13 | `views/target_dish.py` | `shopping_list` ne contient plus de facultatifs : « les obligatoires sont présélectionnés » et le bouton « Ajouter les facultatifs à la liste » (cas `complete: true`, où la liste est désormais vide) ne servent plus |

### À décider ou à faire côté backend (membres 2 et 4)

| # | Écart | Conséquence pour l'interface |
|---|---|---|
| B6 | **Réglé le 7 décembre** : inventaire vide ou tout périmé → `422 empty_inventory`, sans appel au LLM (`/generate`, `/suggestion`) | Afficher le message et un lien vers l'inventaire |
| B8 | **Réglé le 7 décembre** : `/generate` accepte une requête sans corps | Rien à faire (`{}` reste accepté) |
| B9 | Plages horaires de `/suggestion` non validées par l'équipe | Utiliser le `meal_type` reçu |
