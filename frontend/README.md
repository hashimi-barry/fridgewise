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

### Voir l'interface sans backend (mode démo)

Le mode démo ajoute sur la connexion un bouton « Explorer en mode démo » et une page
« Système de design » avec des données fictives. Local uniquement.

```bash
FRIDGEWISE_DEMO=1 streamlit run app.py          # macOS / Linux
```

```powershell
$env:FRIDGEWISE_DEMO = "1"; streamlit run app.py  # Windows PowerShell
```

Le thème suit le réglage clair/sombre du système ; il se change aussi dans le menu ⋮ → Settings.

## Vérifier

```bash
ruff check . && ruff format --check .
pytest
```

## Organisation

```
frontend/
├── app.py                 # point d'entrée : configuration, état, st.navigation
├── views/                 # un fichier par écran (aucun appel réseau direct)
├── fridgewise_ui/
│   ├── navigation.py      # registre des écrans + contrôle d'accès
│   ├── state.py           # clés de st.session_state (source unique)
│   ├── config.py          # variables d'environnement (mode démo)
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
