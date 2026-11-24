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
      1 échec + 7 erreurs (`AttributeError: 'NoneType' object has no attribute 'encode'`).
      Correctif possible : `if not ADMIN_URL: pytest.skip(...)` au début de la fixture `database`.
- [ ] `test_api_role_has_no_direct_table_access` n'utilise aucune fixture : il suppose que la base
      de test a déjà été créée par un autre test (dépend de l'ordre d'exécution). Lui ajouter la
      fixture `database`.

*(Liste complétée au fil des étapes : inclusion du routeur dans `main.py`, enregistrement de la
recette et du journal, déclencheur de `/suggestion` selon l'heure, endpoints `/shopping-list`.)*
