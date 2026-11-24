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
| `LLM_PROVIDER` | `fake` (réponses simulées, aucun appel réseau), `real` (à brancher plus tard) | `fake` | `app/services/llm/settings.py` |

Valeur inconnue → erreur au démarrage.

## Client LLM (`app/services/llm/`)

| Fichier | Rôle |
|---|---|
| `client.py` | `LLMClient.complete(messages) -> str` (texte brut) ; `LLMUnavailableError` → HTTP 502 |
| `fake.py` | `FakeLLMClient` : file de réponses (tests, une exception dans la file simule une panne) ou `responder` (développement) ; enregistre chaque appel dans `calls` |
| `real.py` | `RealLLMClient` : stub, lève `LLMUnavailableError` tant que le fournisseur n'est pas choisi |
| `factory.py` | `get_llm_client()` : dépendance FastAPI, choisit selon `LLM_PROVIDER` |

Le client ne parse ni ne valide rien : une réponse reçue mais invalide est traitée par le
validateur (régénération) ; seule une absence de réponse donne 502.

## À faire côté backend (membre 2)

Le membre 4 ne modifie aucun fichier existant. Pour intégrer le module :

- [ ] Ajouter `LLM_PROVIDER=fake` dans `backend/.env.example` (avec le commentaire de la section ci-dessus).
- [ ] Mentionner `LLM_PROVIDER` et le format de sortie de ce module dans `docs/api-contracts.md`
      (section 6 : remplacer la proposition `/recipes/generate` par un lien vers ce document).
- [ ] Ajouter `httpx2` dans `backend/requirements-dev.txt` : avec une installation neuve
      (Starlette ≥ 1.10), `fastapi.testclient` refuse de s'importer sans lui, et **aucun** test
      ne démarre (`ImportError while loading conftest`).
- [ ] Tests d'intégration jamais ignorés sans base : le `pytestmark = pytest.mark.skipif(...)`
      de `tests/integration/conftest.py` n'a aucun effet, pytest n'applique pas un `pytestmark`
      défini dans un `conftest.py`. Sans `FRIDGEWISE_TEST_ADMIN_URL`, `pytest -q` donne
      1 échec + 11 erreurs depuis la PR #3 (`AttributeError: 'NoneType' object has no attribute 'encode'`).
      Correctif possible : `if not ADMIN_URL: pytest.skip(...)` au début de la fixture `database`.
- [ ] `test_api_role_has_no_direct_table_access` n'utilise aucune fixture : il suppose que la base
      de test a déjà été créée par un autre test (dépend de l'ordre d'exécution). Lui ajouter la
      fixture `database`.

Remarques issues de la relecture de la PR #3 (`feature/recipes`) :

- [ ] `find_excluded_ingredients` ne reconnaît pas la ligature « œ » : `_words("bœuf")` donne
      `{"b", "uf"}`. Exclure « bœuf » laisse passer « Boeuf haché », et inversement ; idem
      « œufs » / « oeufs ». Correctif possible : remplacer `œ`→`oe` et `æ`→`ae` avant la
      normalisation NFKD. (Le membre 4 le contourne de son côté avant d'appeler la fonction.)
- [ ] `POST /recipes` ne contrôle les exclusions que sur le nom de l'ingrédient, pas sur le nom
      du lot lié : « Beurre » lié au lot « Beurre d'arachide » passe si « arachide » est exclu.
- [ ] Journal des tentatives et des rejets (livrable 7) : aucune table. La génération renvoie
      `attempts` (sortie brute, erreurs, acceptée ou non), y compris dans le 422 ; à enregistrer.
- [ ] `RecipeCreate` ne garde ni `statut` (manquant obligatoire / facultatif), ni `substitut`,
      ni `justification`, ni le type de repas : seulement dans `llm_payload`, que l'API ne renvoie
      pas. À exposer si le frontend doit les afficher.
- [ ] Pas de test unitaire des routes `/recipes` : `tests/conftest.py` ne remplace pas `get_recipe_repo`.
- [ ] `docs/api-contracts.md` : section 6, `/shopping-list` est maintenant au membre 2 ; le code
      `invalid_recipe` manque dans le tableau des erreurs de la section 0.

*(Liste complétée au fil des étapes : inclusion du routeur dans `main.py`, déclencheur de
`/suggestion` selon l'heure, endpoints `/shopping-list`.)*
