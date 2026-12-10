# FridgeWise

**Gestion d'inventaire alimentaire et génération de repas assistées par LLM.**

FridgeWise tient l'inventaire de votre frigo à jour à partir de vos achats (saisie ou photo), puis propose des
repas réalisables avec ce stock, en utilisant d'abord ce qui expire bientôt. Le public visé : les étudiants,
qui ont un budget serré et peu de temps, et toute personne qui cuisine au quotidien.

Projet de session du cours **8IAR201 - Intelligence artificielle générative et ses applications** (UQAC,
automne 2026, professeur Pascal E. Fortin).

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Architecture](#architecture)
- [Démarrage rapide](#démarrage-rapide)
- [Utiliser le vrai LLM (Claude)](#utiliser-le-vrai-llm-claude)
- [Tests](#tests)
- [Structure du dépôt](#structure-du-dépôt)
- [Documentation](#documentation)
- [Résultats d'évaluation](#résultats-dévaluation)
- [Sécurité](#sécurité)
- [Travailler sur le projet](#travailler-sur-le-projet)
- [Équipe](#équipe)

## Fonctionnalités

| Écran | Ce qu'il fait |
|---|---|
| Tableau de bord | Aliments à utiliser en priorité et suggestion de repas selon l'heure (déjeuner, dîner, souper, collation) |
| Inventaire | Ajout, modification, suppression ; état de chaque aliment (à jour, bientôt périmé, périmé, date inconnue) |
| Ajout par photo | Le LLM lit une photo d'emballage ou un reçu ; les produits et les dates de péremption sont **proposés**, puis modifiables avant l'ajout |
| Repas sur demande | Recette générée à partir du stock, avec une justification ; le LLM propose, un **validateur** vérifie (aliments inventés, quantités, unités, aliments périmés, préférences) et fait régénérer au besoin |
| Plat ciblé | Pour un plat demandé (« une quiche ») : ingrédients disponibles et manquants, liste d'épicerie, recette |
| Recette | Ingrédients obligatoires et facultatifs (avec substitut), étapes, note de 1 à 5 ; préparer la recette retire les quantités du stock |
| Liste d'épicerie | Articles à acheter ; un article acheté entre dans l'inventaire |
| Profil | Préférences alimentaires, aliments exclus, temps de préparation maximal, taille du foyer |

Chaque génération est **journalisée** (tentatives, erreurs du validateur, jetons, coût) et consultable par l'API
`GET /api/v1/generations`.

## Architecture

```mermaid
flowchart LR
    U[Utilisateur] --> F["Frontend Streamlit<br/>frontend/ · port 8501"]
    F -->|HTTP + JWT| B["Backend FastAPI<br/>backend/ · port 8000"]
    B -->|"psycopg · RLS par utilisateur"| D[("PostgreSQL 16<br/>Docker · port 5432")]
    B -->|"génération et extraction<br/>(mode real)"| L["Claude Haiku 5.5<br/>API Anthropic"]
```

- **Frontend** (`frontend/`) : Streamlit. Il ne parle qu'au backend, n'a aucun secret et peut tourner avec un
  backend simulé (`mock`).
- **Backend** (`backend/`) : FastAPI. Authentification (JWT, argon2id), inventaire, recettes, liste d'épicerie,
  génération des recettes (`app/services/generation/`), extraction des photos (`app/services/extraction/`).
- **Base de données** (`database/`) : PostgreSQL 16 dans Docker. Les migrations et un compte de démonstration
  sont appliqués au premier démarrage. La sécurité au niveau des lignes (RLS) isole les données de chaque
  utilisateur.
- **LLM** : Claude Haiku 5.5. Par défaut, le LLM est **simulé** (`fake`) : tout fonctionne sans clé, sans
  réseau et sans coût.

## Démarrage rapide

Prérequis : **Git**, **Docker** (Docker Desktop sous Windows et macOS) et **Python 3.11 ou plus récent**.
Les commandes se lancent depuis la racine du dépôt, sauf indication contraire.

### 1. Base de données

```bash
git clone https://github.com/hashimi-barry/fridgewise.git
cd fridgewise
cp .env.example .env          # Windows (PowerShell) : copy .env.example .env
docker compose up -d
docker compose logs db        # doit se terminer par « [fridgewise] base prête »
```

Le compte de démonstration **demo@fridgewise.dev / demo1234** est créé avec 10 aliments, dont des épinards
à utiliser demain et un yogourt périmé. Les dates sont calculées à partir du jour où la base est créée.

Le port 5432 est déjà pris ? Mettre `DB_PORT=5433` dans `.env` à la racine, et le même port dans
`DATABASE_URL` de `backend/.env`.

### 2. Backend (terminal 1)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate     # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env          # Windows : copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # coller le résultat dans JWT_SECRET de backend/.env
uvicorn app.main:app --reload
```

Documentation interactive de l'API (Swagger) : http://localhost:8000/docs

### 3. Frontend (terminal 2)

```bash
cd frontend
python -m venv .venv
source .venv/bin/activate     # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Puis, pour utiliser le vrai backend avec le bouton « Explorer en mode démo » :

```powershell
# Windows (PowerShell)
$env:FRIDGEWISE_DEMO = "1"; $env:FRIDGEWISE_API_MODE = "http"; python -m streamlit run app.py
```

```bash
# macOS ou Linux
FRIDGEWISE_DEMO=1 FRIDGEWISE_API_MODE=http streamlit run app.py
```

Ouvrir http://localhost:8501. Sans `FRIDGEWISE_API_MODE=http`, le mode démo utilise un backend simulé et
fonctionne sans base ni backend.

### Repartir de zéro

```bash
docker compose down -v && docker compose up -d
```

À faire après avoir récupéré une nouvelle migration, ou pour remettre le compte de démonstration à son état
initial.

## Utiliser le vrai LLM (Claude)

Deux variables de `backend/.env` choisissent le fournisseur, indépendamment l'une de l'autre :

| Variable | Sert à | Valeurs | Défaut |
|---|---|---|---|
| `LLM_PROVIDER` | Génération des recettes (`/recipes/generate`, `/target`, `/suggestion`) | `fake` ou `real` | `fake` |
| `VISION_PROVIDER` | Extraction des photos (`/ai/extract`) | `fake` ou `real` | `fake` |
| `LLM_MODEL` | Modèle Claude appelé en mode `real` | identifiant du modèle | `claude-haiku-5-5` |
| `ANTHROPIC_API_KEY` | Clé de l'API Anthropic, requise en mode `real` | — | vide |

```
LLM_PROVIDER=real
ANTHROPIC_API_KEY=<votre clé>
```

- La clé va **uniquement** dans `backend/.env`, exclu du dépôt par `.gitignore` : jamais dans
  `.env.example`, le code, un commit ou une capture d'écran.
- Chaque appel réel coûte de l'argent (environ 0,001 $ US par recette). Remettre `LLM_PROVIDER=fake` pour
  lancer les tests.
- `VISION_PROVIDER=real` répond `502` tant que le client de vision réel (`RealVisionClient`) n'est pas branché
  dans l'application. Le prompt d'extraction a déjà été évalué avec Claude Haiku 5.5 (voir plus bas).

## Tests

```bash
# Backend : tests unitaires (sans base, LLM simulé)
cd backend && pytest -q

# Backend : tests de bout en bout sur la base Docker (crée puis supprime « fridgewise_test »)
FRIDGEWISE_TEST_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest -q
# PowerShell : $env:FRIDGEWISE_TEST_ADMIN_URL="postgresql://postgres:postgres@localhost:5432/postgres"; pytest -q

# Frontend : unitaires, puis tests en direct contre le backend lancé sur le port 8000
cd frontend && ruff check . && pytest
FRIDGEWISE_INTEGRATION_URL=http://localhost:8000 pytest tests/integration
```

Après un changement de l'API, régénérer l'instantané du contrat utilisé par les tests du frontend (depuis la
racine, avec l'environnement Python du backend) : `python frontend/scripts/update_openapi_snapshot.py`.

L'intégration continue (GitHub Actions) lance les tests du frontend avec Python 3.11 et 3.13.

## Structure du dépôt

```
fridgewise/
├── backend/                 API FastAPI (README : backend/README.md)
│   ├── app/
│   │   ├── routers/         routes : auth, profile, inventory, recipes, generation, suggestion,
│   │   │                    stock, shopping-list, ai (extraction), categories
│   │   ├── services/
│   │   │   ├── generation/  prompts, validateur, boucle de régénération
│   │   │   ├── extraction/  lecture des photos (client de vision, prompts)
│   │   │   └── llm/         client Claude, client simulé, configuration
│   │   ├── schemas/         modèles Pydantic (contrat JSON)
│   │   └── repositories/    requêtes SQL
│   ├── eval/                bancs d'évaluation (extraction et génération)
│   └── tests/               unitaires et intégration PostgreSQL
├── frontend/                interface Streamlit (README : frontend/README.md)
│   ├── app.py               point d'entrée
│   ├── views/               un fichier par écran
│   ├── fridgewise_ui/       API (HTTP ou simulée), contrats, composants, design
│   └── tests/
├── database/
│   ├── migrations/          0000 à 0008, appliquées dans l'ordre
│   ├── seed.sql             compte de démonstration
│   └── docker/init.sh       initialisation du conteneur
├── data/eval/               jeux d'évaluation (photos, scénarios) et résultats
├── docs/                    documentation détaillée (ci-dessous)
├── docker-compose.yml       PostgreSQL 16
└── .env.example             variables de docker-compose
```

## Documentation

| Document | Contenu |
|---|---|
| [`backend/README.md`](backend/README.md) | Installation du backend, sécurité, règles pour ajouter un module |
| [`frontend/README.md`](frontend/README.md) | Installation du frontend, modes de fonctionnement, organisation |
| [`docs/api-contracts.md`](docs/api-contracts.md) | Contrat de l'API : routes, formats, codes d'erreur |
| [`docs/database-schema.md`](docs/database-schema.md) | Schéma de la base, migrations, RLS |
| [`docs/generation.md`](docs/generation.md) | Module de génération : prompts, validateur, régénération, journal |
| [`docs/generation-contrat-frontend.md`](docs/generation-contrat-frontend.md) | Ce que chaque écran reçoit des routes de génération |
| [`docs/evaluation.md`](docs/evaluation.md) | Évaluation de l'extraction par photo |
| [`docs/evaluation_prompts.md`](docs/evaluation_prompts.md) | Historique des prompts d'extraction |
| [`docs/evaluation-generation.md`](docs/evaluation-generation.md) | Évaluation de la génération de recettes |
| [`docs/frontend/PLAN.md`](docs/frontend/PLAN.md) | Plan de progression du frontend |
| [`data/eval/README.md`](data/eval/README.md) | Jeu d'évaluation de l'extraction et lancement du banc |

## Résultats d'évaluation

Mesures faites avec Claude Haiku 5.5, détaillées dans `docs/`.

| Module | Jeu | Résultat |
|---|---|---|
| Extraction par photo | 20 photos (15 emballages, 5 reçus) | Prompt v2 : 97 à 99 % de bonnes réponses par champ (nom, quantité, unité, date), pour un objectif de 85 % |
| Génération de recettes | 20 scénarios × 2 conditions × 2 passages = 80 générations | 100 % de recettes acceptées, 0 hallucination dans une recette acceptée, 100 % des scénarios utilisent un aliment à écouler ; coût total d'environ 0,09 $ US |

## Sécurité

- **Isolation des données** : l'API se connecte avec un rôle PostgreSQL sans droit sur les tables, puis agit
  au nom de l'utilisateur ; les politiques RLS filtrent chaque ligne.
- **Authentification** : mots de passe hachés avec argon2id, jeton d'accès JWT de 60 minutes, jeton de
  rafraîchissement à usage unique.
- **Secrets** : uniquement dans des fichiers `.env`, exclus du dépôt. Le frontend n'a aucun secret.
- **LLM** : sa réponse n'est jamais crue sur parole. Le validateur refuse un aliment absent du stock, une
  quantité trop grande, un aliment périmé ou exclu, et les noms d'aliments sont traités comme des données,
  pas comme des consignes (injection de prompt testée dans l'évaluation).

## Travailler sur le projet

- Branche principale de travail : `develop`. Une branche par tâche (`feature/…`, `fix/…`, `docs/…`), puis
  une pull request vers `develop`, relue par un autre membre.
- Modifier le schéma = **nouvelle migration** dans `database/migrations/`, jamais une migration déjà
  fusionnée ; puis `docker compose down -v && docker compose up -d` chez chacun.
- Avant une PR : tests du backend et du frontend, y compris les tests en direct si l'API change.

## Équipe

| Membre | Rôle |
|---|---|
| Thierno Issa Diallo | Frontend Streamlit |
| Mouhamadou Hassimiou Barry | Backend, inventaire, base de données, dépôt |
| Mouctar Daffé | Extraction par photo |
| Mamadou Lamine Barry | Génération des recettes |
