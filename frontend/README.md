# Frontend FridgeWise (Streamlit)

Interface utilisateur de FridgeWise — Membre 1. Plan de progression : [`docs/frontend/PLAN.md`](../docs/frontend/PLAN.md).

## Démarrer

Prérequis : Python 3.11 ou plus récent.

```bash
cd frontend
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
streamlit run app.py             # http://localhost:8501
```

### Modes de fonctionnement

| Variable | Rôle | Défaut |
|---|---|---|
| `FRIDGEWISE_DEMO=1` | Bouton « Explorer en mode démo » et page « Système de design » | désactivé |
| `FRIDGEWISE_API_MODE` | `mock` (backend simulé) ou `http` (vrai backend) | `mock` si démo, sinon `http` |
| `FRIDGEWISE_BACKEND_URL` | Adresse du backend FastAPI | `http://localhost:8000` |

L'état de la liaison s'affiche en bas de la barre latérale.

**Sans backend** (données fictives) :

```powershell
$env:FRIDGEWISE_DEMO = "1"; python -m streamlit run app.py
```

**Avec le vrai backend** (démarré selon `backend/README.md`) : le bouton démo se connecte au
compte `demo@fridgewise.dev` du `seed.sql`.

```powershell
$env:FRIDGEWISE_DEMO = "1"; $env:FRIDGEWISE_API_MODE = "http"; python -m streamlit run app.py
```

Sous macOS ou Linux : `FRIDGEWISE_DEMO=1 FRIDGEWISE_API_MODE=http streamlit run app.py`.

## Vérifier

```bash
ruff check . && ruff format --check .
pytest                                    # unitaires (sans backend)
FRIDGEWISE_INTEGRATION_URL=http://localhost:8000 pytest tests/integration   # vrai backend
```

Contrat d'API : après un changement côté backend, régénérer l'instantané depuis la racine du
dépôt (avec l'environnement Python du backend), puis relancer `pytest` :

```bash
python frontend/scripts/update_openapi_snapshot.py
```

## Organisation

```
frontend/
├── app.py                 # point d'entrée : configuration, état, st.navigation
├── views/                 # un fichier par écran (aucun appel réseau direct)
├── fridgewise_ui/
│   ├── navigation.py      # registre des écrans + contrôle d'accès
│   ├── state.py           # clés de st.session_state (source unique)
│   ├── config.py          # variables d'environnement (démo, mode d'API, URL)
│   ├── contracts/         # modèles Pydantic calqués sur le backend
│   ├── api/               # get_api() : HttpApi (vrai backend) ou MockApi (simulé)
│   ├── components.py      # composants d'interface réutilisables
│   └── design/            # jetons, styles.css (animations), logo, application du thème
├── static/fonts/          # Inter et Fraunces auto-hébergées (licence OFL)
├── tests/                 # pytest + streamlit.testing.v1.AppTest
└── .streamlit/config.toml # configuration (aucun secret)
```

Ajouter un écran : créer `views/mon_ecran.py`, puis l'ajouter à `PAGES` dans
`fridgewise_ui/navigation.py`. Les tests vérifient automatiquement qu'il existe, qu'il s'affiche
et qu'il n'est pas accessible sans connexion s'il est privé.

## Règles de sécurité

- Aucun secret dans le frontend ni dans le dépôt : seule l'URL du backend sera configurable.
- Le jeton d'accès reste dans `st.session_state` ; il n'est jamais mis en cache, journalisé ou affiché.
- Pas de `unsafe_allow_html` ni de `st.html` pour du texte venant de l'utilisateur ou du LLM.
