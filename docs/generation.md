# FridgeWise — Module « Génération et validation des repas » (membre 4)

> Statut : en cours (branche `feature/ai-recipes`). Ce document est complété à chaque étape.

## Principe

Le LLM propose, le logiciel vérifie et décide. Le module **n'écrit jamais en base** :
il lit le stock et le profil avec les dépôts existants (lecture seule), puis renvoie
la recette validée **et la liste des tentatives** (sortie brute, erreurs, acceptée ou non).
L'enregistrement (`recipes`, `recipe_ingredients`, `shopping_list_items`) et la
journalisation sont faits par le backend (membre 2).

## Configuration

| Variable | Valeurs | Défaut | Lue par |
|---|---|---|---|
| `LLM_PROVIDER` | `fake` (réponses simulées, aucun appel réseau), `real` (Claude, via le SDK `anthropic`) | `fake` | `app/services/llm/settings.py` |
| `LLM_MODEL` | identifiant du modèle Claude appelé quand `LLM_PROVIDER=real` | `claude-haiku-5-5` | `app/services/llm/settings.py` |
| `VISION_PROVIDER` | extraction des photos seulement (`/ai/extract`) : `fake` ou `real` ; indépendante de `LLM_PROVIDER` | `fake` | `app/services/llm/settings.py` |
| `ANTHROPIC_API_KEY` | clé d'API Anthropic, **uniquement** dans `backend/.env` (ignoré par git) | aucune | `app/services/llm/settings.py` |

Valeur inconnue → erreur au démarrage.

## Client LLM (`app/services/llm/`)

| Fichier | Rôle |
|---|---|
| `client.py` | `LLMClient.complete(messages) -> str` (texte brut) ; `LLMUnavailableError` → HTTP 502 |
| `fake.py` | `FakeLLMClient` : file de réponses (tests, une exception dans la file simule une panne) ou `responder` (développement) ; enregistre chaque appel dans `calls` |
| `real.py` | `RealLLMClient` : Claude via le SDK officiel `anthropic` (importé au premier appel seulement) |
| `factory.py` | `get_llm_client()` : dépendance FastAPI, choisit selon `LLM_PROVIDER` |

Le client ne parse ni ne valide rien : une réponse reçue mais invalide est traitée par le
validateur (régénération) ; seule une absence de réponse donne 502.

### Client réel (`real.py`)

- Appel : `messages.create` avec `model = LLM_MODEL`, `max_tokens = 4000`,
  `output_config = {"effort": "low"}` (défaut du modèle : `medium`), pensée adaptative par défaut,
  délai de 60 s, 2 nouvelles tentatives du SDK (connexion, 429, 5xx).
- Les messages `system` passent dans le paramètre `system=` ; le premier et le dernier message
  doivent venir de l'utilisateur (Haiku 5.5 refuse une réponse pré-remplie), sinon rien n'est envoyé.
- Deviennent `LLMUnavailableError` (502) : clé ou SDK absent, erreur réseau ou délai, erreur HTTP de
  l'API, `stop_reason` `refusal` (Haiku 5.5 n'a pas de modèle de repli côté serveur) ou
  `max_tokens`, réponse sans texte. Le message d'erreur ne contient jamais la clé.
- Coût : après chaque appel, `last_usage` (jetons d'entrée et de sortie, et `cost_usd`) ; `usages`
  garde tous les appels du client (une génération en fait jusqu'à 3). Les jetons de sortie
  comprennent le raisonnement, facturé comme sortie. Tarifs de Claude Haiku 5.5 (page Pricing,
  vérifiés le 2 décembre 2026) : 0,10 $ / 0,50 $ par million de jetons d'entrée / de sortie,
  0,50 $ / 2,50 $ au-delà de 100 000 jetons d'entrée. Autre modèle : `cost_usd` vaut `None`.
- Journal : `provider` vaut `anthropic/<LLM_MODEL>`, par exemple `anthropic/claude-haiku-5-5`
  (le client simulé : `fake`), coupé à 40 caractères. La colonne `generation_runs.provider`
  (migration 0005) accepte tout texte de 1 à 40 caractères, sans liste de valeurs, et l'API la
  renvoie telle quelle (`str`) : le modèle est donc enregistré sans migration. Les jetons et le coût
  de chaque tentative sont enregistrés dans `generation_attempts` (migration 0008, membre 2), à partir de `usages`.
- Tests : `tests/test_generation_real.py`, avec le vrai client du SDK branché sur un transport HTTP
  simulé (aucun appel réseau) ; sans le SDK, ces tests-là sont sautés.

## Sortie attendue du LLM (`app/schemas/generation.py`)

```json
{ "titre": "Omelette aux épinards", "type_repas": "souper", "temps_min": 15,
  "ingredients": [
    { "item_id": "uuid-du-lot", "nom": "Oeufs", "quantite": 3, "unite": "unit", "statut": "disponible" },
    { "item_id": null, "nom": "Ciboulette", "quantite": 5, "unite": "g",
      "statut": "manquant_facultatif", "substitut": "Persil" } ],
  "etapes": ["Battre les oeufs", "Cuire 5 min"],
  "justification": "Les oeufs expirent dans 2 jours" }
```

`type_repas` : `dejeuner` (matin), `diner` (midi), `souper` (soir), `collation`.
`statut` : `disponible` (avec `item_id`), `manquant_obligatoire` (seulement `/target`),
`manquant_facultatif` (`substitut` conseillé). Champs en trop ignorés ; bloc ```` ```json ```` accepté.

## Validateur (`app/services/generation/validator.py`)

Toutes les erreurs sont renvoyées ensemble, au format de `POST /recipes` (`{field, code, message}`),
avec `field` exprimé dans le JSON du LLM (ex. `ingredients.2.quantite`) pour qu'il se corrige.

| `code` | Règle | Source |
|---|---|---|
| `empty_output`, `invalid_json`, `output_too_long`, `invalid_format` | forme de la réponse | `parsing.py` |
| `item_not_found` | (a) `item_id` absent de l'inventaire (inventé, ou pas un UUID) | `check_stock` (membre 2) + membre 4 |
| `expired_item` | (a) lot **périmé** (`expiry_status = expired`) utilisé comme `disponible` ; avant le 5 décembre, seul le prompt l'interdisait. Le déclarer manquant reste permis | membre 4 |
| `missing_item_id`, `unexpected_item_id` | `disponible` sans `item_id`, ou manquant avec `item_id` | membre 4 |
| `insufficient_stock` | (b) quantité convertie > stock du lot (cumulée si le lot sert deux fois) | `check_stock` (membre 2) |
| `unknown_unit`, `invalid_quantity`, `unit_mismatch` | (c) unité inconnue, quantité ≤ 0 ou illisible, unité ≠ celle du lot | `normalize_quantity` + `check_stock` |
| `missing_required_not_allowed` | (d) `manquant_obligatoire` hors `/target` | membre 4 |
| `excluded_ingredient` | (e) terme exclu dans le nom, le **lot lié** ou le substitut | `find_excluded_ingredients` (membre 2) |
| `dietary_conflict` | (e) préférence alimentaire non respectée | `dietary.py` |
| `too_long` | (e) `temps_min` > min(temps max du profil, temps disponible) | membre 4 |
| `wrong_meal_type` | `type_repas` ≠ type demandé | membre 4 |
| `available_in_stock` | ingrédient déclaré manquant alors qu'il est en stock (lot de même nom, même unité, non périmé, quantité suffisante, plusieurs lots additionnés) ; le message donne l'`item_id` | membre 4 (comparaison des noms : `find_excluded_ingredients`) |
| `invalid_recipe_format` | refusé par `RecipeCreate` (ex. `llm_payload` > 64 Ko) | membre 2 |

Recette valide → **corps exact de `POST /recipes`** (`RecipeCreate`) : `servings` = taille du foyer,
`prep_minutes` = `temps_min`, `instructions` = `etapes`, ingrédients convertis en `g`/`ml`/`unit`,
`inventory_item_id` = `item_id` pour `disponible` et `null` pour un manquant, `llm_payload` = le JSON
du LLM tel quel (statut, substitut, justification, type de repas y sont conservés).
En `/target`, si un obligatoire manque : aucune erreur, mais pas de `RecipeCreate` (rien à enregistrer).

### Limites du contrôle des préférences (à citer dans le rapport)

Les préférences sont envoyées au LLM dans le prompt ; `dietary.py` n'est qu'un **filet de sécurité** :
liste de mots-clés de base pour végétarien, pescétarien, végétalien/vegan, sans gluten, sans lactose,
sans porc. Pas de synonymes ni de produits transformés (bouillon, sauces) ; quelques exceptions
contre les faux positifs (« lait de coco », « pâte de tomate », « farine de riz »), pas toutes.
Une préférence hors de cette liste (ex. « halal », « keto ») n'est contrôlée que par le prompt
(`unsupported_preferences()`). Les exclusions ont les mêmes limites (pas de synonymes) : le prompt
insiste donc sur les synonymes et dérivés.

## Prompt et boucle de régénération

**Prompt** (`app/services/generation/prompts.py`, version `PROMPT_VERSION = "v2"`) :
- message système : règles fixes (item_id recopiés, priorité `expiring_soon`, pas d'aliment `expired`,
  aliment `unknown` (sans date, ex. ajouté par photo) utilisable mais jamais prioritaire,
  unités `g`/`ml`/`unit`, exclusions **avec synonymes et dérivés**, préférences, temps, type de repas,
  portions, statuts, `manquant_obligatoire` réservé à `/target`, « oe » au lieu de « œ », format JSON) ;
- message utilisateur : un seul bloc `<donnees>…</donnees>` en JSON (demande, profil, inventaire trié
  par péremption avec `jours_avant_peremption` et `statut_peremption`). Les aliments sans date
  arrivent en dernier (`order by expiry_date asc nulls last` dans `GET /inventory`), avec
  `jours_avant_peremption: null` et `statut_peremption: "unknown"`.

`v2` (27 nov.) : règle 2 précisée pour les aliments `unknown`. `prompt_version` étant enregistré
avec chaque génération, les résultats `v1` et `v2` restent comparables séparément.

**Injection de prompt** : les textes de l'utilisateur (noms, exclusions, préférences, plat) ne vont
jamais dans le message système ; dans le bloc, `<` et `>` sont encodés (`<`) pour qu'un nom
d'aliment ne puisse pas fermer le bloc, les caractères de contrôle sont retirés, les longueurs bornées.
Le système dit d'ignorer toute instruction du bloc. Et surtout, le validateur décide : un nom
d'aliment qui « ordonne » d'utiliser 99 kg de caviar ne produit qu'une recette rejetée.

**Boucle** (`loop.py`, `generate_recipe(llm, ctx)`) : 1 appel + au plus 2 régénérations. Une sortie
rejetée est renvoyée au LLM (message `assistant`) suivie de la liste des erreurs (message `user`).
Résultat `GenerationResult` : `ok`, `recipe_create` (corps de `POST /recipes`), `validation`
(ingrédients classés), `provider`, `prompt_version` et `attempts` :

```json
[{ "attempt": 1, "raw_output": "{…}", "accepted": false,
   "errors": [{"field": "ingredients.0.item_id", "code": "item_not_found", "message": "…"}] },
 { "attempt": 2, "raw_output": "{…}", "accepted": true, "errors": [] }]
```

LLM sans réponse → `GenerationUnavailableError` (502), qui porte aussi les tentatives déjà faites
(la dernière a `raw_output: null` et le code `llm_unavailable`).

**LLM de développement** (`dev_responder.py`, `LLM_PROVIDER=fake`) : sans réseau, prend jusqu'à 3
aliments non périmés dans l'ordre de péremption. Il ignore volontairement exclusions et préférences ;
à la régénération, il retire les ingrédients cités dans les erreurs — la boucle est visible en démo.

En mode `/target` (B5), il suit le plat demandé : une dizaine de plats courants (`dev_dishes.py` :
omelette, pâtes à la crème, carbonara, quiche, curry, riz frit, soupe aux tomates, crêpes, pizza,
salade, chili), reconnus par mots-clés ; quantités par portion × taille du foyer. Chaque ingrédient
est lié à un lot s'il y en a assez (même règle de noms que le validateur : unité identique, lot non
périmé), sinon déclaré `manquant_obligatoire` ou `manquant_facultatif` avec un substitut. Avec le
compte démo, « Omelette » donne `complete: true`, « Pâtes à la crème » donne `complete: false`
(crème à acheter). Plat inconnu : les mots du plat trouvés dans le stock (« Tajine de poulet » →
« Poitrine de poulet ») et le mot principal restant comme manquant obligatoire. Tests :
`tests/test_generation_dev_target.py`.

## Mode plat ciblé (`target.py`)

`target_outcome(validation, ctx)` sur la validation acceptée d'une génération `mode="target"` :

```json
{ "complete": false, "recipe_create": null,
  "classification": {
    "available":        [{"name": "Pâtes penne", "quantity": 200.0, "unit": "g", "inventory_item_id": "uuid", "substitute": null}],
    "missing_required": [{"name": "Crème 35 %", "quantity": 200.0, "unit": "ml", "inventory_item_id": null, "substitute": null}],
    "missing_optional": [{"name": "Basilic", "quantity": 5.0, "unit": "g", "inventory_item_id": null, "substitute": "Persil séché"}] },
  "shopping_list": [{"name": "Crème 35 %", "quantity": 200.0, "unit": "ml"}, {"name": "Basilic", "quantity": 5.0, "unit": "g"}] }
```

- Le classement est celui du LLM **vérifié** : lots existants et suffisants (`check_stock`), et aucun
  « manquant » qui serait en stock (`available_in_stock`, sinon régénération).
- `complete` = aucun `missing_required` → `recipe_create` est le corps de `POST /recipes` à enregistrer.
- `shopping_list` = `shopping_needs` (membre 2) sur les ingrédients validés : manquants entiers, plus
  le manque éventuel des lots liés. Affichage seulement.

## Suggestion selon l'heure (`suggestion.py`)

**`POST /api/v1/recipes/suggestion`** → `201` : comme `/generate`, mais le type de repas n'est pas
demandé, il est déduit de l'heure locale. Entrée facultative : `{ "available_minutes": 30 }` (corps
vide accepté). Sortie : celle de `/generate` (`recipe`, `meal_type` = type choisi, `generation`).
Mêmes erreurs : `generation_failed` (422), `llm_unavailable` (502), `invalid_recipe` (422).

> **Proposition à valider par l'équipe** (décision en attente) — plages horaires :
>
> | Heure locale | `meal_type` |
> |---|---|
> | 5 h à 10 h 59 | `dejeuner` |
> | 11 h à 14 h 59 | `diner` |
> | 17 h à 20 h 59 | `souper` |
> | 15 h à 16 h 59, 21 h à 4 h 59 | `collation` |
>
> Tout est dans la constante `MEAL_HOURS` de `app/services/generation/suggestion.py` (heures de début
> et de fin incluses) : c'est le seul endroit à modifier.

- **Fuseau** : `app_timezone` (`America/Toronto` par défaut), lu par `local_now()`. Un instant sans
  fuseau est refusé. Amélioration prévue : l'heure locale envoyée par le frontend.
- **POST et non GET** : la route appelle le LLM et **enregistre** une recette ; elle n'est ni sûre ni
  idempotente (deux appels = deux recettes). Un `GET /recipes/suggestion` tombe sur
  `GET /recipes/{recipe_id}` et reçoit `422 validation_error` (« suggestion » n'est pas un UUID),
  sans rien générer.
- **Réutilisation** : `app/routers/suggestion.py` importe `_context`, `_Journal`, `_run` et `_save` de
  `app/routers/generation.py` (membre 2) au lieu de les réécrire.
- **Journal** (livrable 7, migration 0005) : chaque suggestion, réussie ou non, est enregistrée avec
  `mode = 'suggestion'` ; `request` contient `available_minutes` s'il est envoyé et le `meal_type`
  **déduit de l'heure** (il n'est pas envoyé par le frontend, mais il faut le garder pour le rapport).
  La réponse contient `generation.log_id`.
- Tests : `tests/test_generation_suggestion.py` (plages, fuseau, boucle) et
  `tests/test_generation_suggestion_api.py` (route, montée sur l'application de test).

## Liste d'épicerie

Le module **n'écrit rien** dans la liste et ne recalcule pas les manquants : il réutilise
`shopping_needs` (`app/services/shopping.py`, membre 2).

- Recette enregistrée (`/generate`, `/target` complet) : la réponse contient l'`id` de la recette ;
  l'ajout réel se fait par **`POST /shopping-list/from-recipe/{recipe_id}`** (membre 2), qui
  recalcule avec le stock actuel, une seule fois par recette.
- `/target` sans recette enregistrable (un obligatoire manque) : `shopping_needs` est appelée
  directement sur les ingrédients validés (lots liés avec leur stock, manquants à `null`) pour
  afficher « il vous manque… ». Rien n'est ajouté : sans recette enregistrée, `from-recipe` n'est
  pas possible ; l'utilisateur peut ajouter les articles un par un (`POST /shopping-list`).
- La liste renvoyée est celle de `shopping_needs`, telle quelle (`name`, `quantity`, `unit`, doublons
  fusionnés). Le statut (`manquant_obligatoire` / `manquant_facultatif`) et le `substitut` restent
  dans le classement des ingrédients de la réponse.

## À faire côté backend (membre 2)

Le membre 4 ne modifie aucun fichier existant. Pour intégrer le module :

- [x] Ajouter `LLM_PROVIDER=fake` dans `backend/.env.example` (avec le commentaire de la section ci-dessus).
- [x] Ajouter le SDK `anthropic` dans `backend/requirements.txt` (testé avec `anthropic==2.16.0`,
      par exemple `anthropic>=2.16,<3`). Sans lui, `LLM_PROVIDER=real` répond 502
      « SDK anthropic non installé » ; les tests et `LLM_PROVIDER=fake` fonctionnent sans lui.
- [x] `backend/.env.example` : le commentaire de `LLM_PROVIDER` disait « real = pas encore
      branché » ; le remplacer par « real = Claude (SDK anthropic), clé ANTHROPIC_API_KEY requise »
      et ajouter `LLM_MODEL=claude-haiku-5-5` (facultatif, c'est le défaut).
- [x] Jetons et coût de chaque tentative enregistrés dans le journal (migration 0008 :
      `input_tokens`, `output_tokens`, `cost_usd` ; le modèle est dans `provider`).
- [x] Mentionner `LLM_PROVIDER` et le format de sortie de ce module dans `docs/api-contracts.md`
      (section 7 : remplacer la proposition `/recipes/generate` par un lien vers ce document).
- [x] Ajouter `httpx2` dans `backend/requirements-dev.txt` : avec une installation neuve
      (Starlette ≥ 1.10), `fastapi.testclient` refuse de s'importer sans lui, et **aucun** test
      ne démarre (`ImportError while loading conftest`).
- [x] Tests d'intégration jamais ignorés sans base : le `pytestmark = pytest.mark.skipif(...)`
      de `tests/integration/conftest.py` n'a aucun effet, pytest n'applique pas un `pytestmark`
      défini dans un `conftest.py`. Sans `FRIDGEWISE_TEST_ADMIN_URL`, `pytest -q` donne
      1 échec + 11 erreurs depuis la PR #3 (`AttributeError: 'NoneType' object has no attribute 'encode'`).
      Correctif possible : `if not ADMIN_URL: pytest.skip(...)` au début de la fixture `database`.
- [x] `test_api_role_has_no_direct_table_access` n'utilise aucune fixture : il suppose que la base
      de test a déjà été créée par un autre test (dépend de l'ordre d'exécution). Lui ajouter la
      fixture `database`.

Remarques issues de la relecture de la PR #3 (`feature/recipes`) :

- [x] `find_excluded_ingredients` ne reconnaît pas la ligature « œ » : `_words("bœuf")` donne
      `{"b", "uf"}`. Exclure « bœuf » laisse passer « Boeuf haché », et inversement ; idem
      « œufs » / « oeufs ». Correctif possible : remplacer `œ`→`oe` et `æ`→`ae` avant la
      normalisation NFKD. (Le membre 4 le contourne de son côté avant d'appeler la fonction.)
- [ ] `POST /recipes` ne contrôle les exclusions que sur le nom de l'ingrédient, pas sur le nom
      du lot lié : « Beurre » lié au lot « Beurre d'arachide » passe si « arachide » est exclu.
- [x] Journal des tentatives et des rejets (livrable 7) : chaque génération, réussie ou non, est enregistrée
      avec toutes ses tentatives dans `generation_runs` / `generation_attempts` (migration 0005) ;
      lecture : `GET /generations` et `GET /generations/{id}`.
- [x] (Réglé par la migration 0007, sauf le type de repas : `optional`, `substitute`, `justification` et la note de 1 à 5 sont gardés et renvoyés par l'API.) `RecipeCreate` ne garde ni `statut` (manquant obligatoire / facultatif), ni `substitut`,
      ni `justification`, ni le type de repas : seulement dans `llm_payload`, que l'API ne renvoie
      pas. À exposer si le frontend doit les afficher.
- [ ] Pas de test unitaire des routes `/recipes` : `tests/conftest.py` ne remplace pas `get_recipe_repo`.
- [x] `docs/api-contracts.md` : le code `invalid_recipe` manque dans le tableau des erreurs de la
      section 0 (ainsi que `already_added` et `duplicate`, ajoutés avec la liste d'épicerie).

Remarque issue de la PR #4 (liste d'épicerie) :

- [ ] `from-recipe` ajoute **tous** les ingrédients sans lot, y compris les `manquant_facultatif`
      (le statut n'est que dans `llm_payload`). À décider : les ajouter quand même, ou les ignorer
      (ce qui demande de conserver le statut, voir la remarque sur `RecipeCreate`).

- [x] Routeur `app/routers/generation.py` (`POST /recipes/generate`, `POST /recipes/target`)
      inclus dans `main.py` ; tests : `tests/test_generation_api.py`.
- [x] `/suggestion` : déclencheur selon l'heure — fait par le membre 4 (`app/routers/suggestion.py`,
      plages à valider par l'équipe, voir « Suggestion selon l'heure »).
- [x] Inclure le routeur de suggestion dans `main.py` : `from app.routers import suggestion`, puis
      `app.include_router(suggestion.router)`. Le test `tests/test_generation_suggestion_api.py`
      fonctionne avant comme après (il ne monte le routeur que s'il est absent).
- [x] Après la fusion de la PR #16 (journal) : `app/routers/suggestion.py` passe le `_Journal` à
      `_run` et `_save` ; les suggestions sont journalisées avec `mode = 'suggestion'` (membre 4).
- [x] PR #16, `tests/test_generation_api.py::test_journal_accepted_with_recipe` échouera après
      fusion : il vérifie `run["prompt_version"] == "v1"` en dur, alors que `PROMPT_VERSION` vaut
      maintenant `"v2"` (règle des aliments `unknown`, voir « Prompt et boucle de régénération »).
      Erreur obtenue : `AssertionError: 'v2' == 'v1'`. Correctif proposé : comparer à la constante,
      `from app.services.generation.prompts import PROMPT_VERSION` puis
      `run["prompt_version"] == PROMPT_VERSION`, pour que le test ne casse plus à chaque version du prompt.
- [x] `docs/api-contracts.md`, section 7 : ajouter `POST /recipes/suggestion` (lien vers la section
      ci-dessus) ; l'exemple `"prompt_version": "v1"` est maintenant `"v2"`.
