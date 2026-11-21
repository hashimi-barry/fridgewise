# FridgeWise — Backend (FastAPI) · Module inventaire et base de données

Tout tourne en local : PostgreSQL dans Docker, l'API sur votre ordinateur.
Aucun service externe, aucun compte à créer.

## 1. Démarrer la base (depuis la racine du dépôt)

Prérequis : Docker Desktop (Windows / macOS) ou Docker Engine (Linux).

```bash
cp .env.example .env            # Windows (PowerShell) : copy .env.example .env
docker compose up -d
docker compose logs db          # doit se terminer par « [fridgewise] base prête »
```

Au premier démarrage, le conteneur applique les migrations de `database/migrations/`
dans l'ordre, puis charge `database/seed.sql` :
compte de démo **demo@fridgewise.dev / demo1234** avec 10 aliments.

| Commande | Effet |
|---|---|
| `docker compose down` | arrête la base, garde les données |
| `docker compose down -v && docker compose up -d` | **repart de zéro** : à faire après avoir récupéré une nouvelle migration |
| `docker compose exec db psql -U postgres -d fridgewise` | console SQL (superutilisateur, pour déboguer) |

Le port 5432 est déjà pris (PostgreSQL installé sur l'ordinateur) ? Mettez `DB_PORT=5433`
dans `.env`, et le même port dans `DATABASE_URL` à l'étape suivante.

## 2. Lancer l'API

```bash
cd backend
python -m venv .venv
source .venv/bin/activate       # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env            # puis mettre une valeur aléatoire dans JWT_SECRET :
python -c "import secrets; print(secrets.token_urlsafe(48))"
uvicorn app.main:app --reload
```

Swagger : http://localhost:8000/docs → `POST /api/v1/auth/login` avec le compte démo,
copier `access_token`, bouton **Authorize**, puis tester `/api/v1/inventory`.

## 3. Tests

```bash
pytest -q                                   # tests unitaires (sans base)

# tests de bout en bout sur la vraie base Docker (crée puis supprime « fridgewise_test ») :
FRIDGEWISE_TEST_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest -q
# PowerShell : $env:FRIDGEWISE_TEST_ADMIN_URL="postgresql://postgres:postgres@localhost:5432/postgres"; pytest -q
```

## Sécurité : comment c'est fait

- **Deux rôles PostgreSQL.** L'API se connecte avec `fridgewise_api`, qui n'a **aucun**
  droit sur les tables de l'application. Pour chaque requête d'un utilisateur, elle ouvre
  une transaction, passe au rôle `authenticated` et indique l'identifiant de l'utilisateur.
  Les politiques RLS filtrent alors les lignes : même un bogue dans une requête SQL ne peut
  pas exposer les données d'un autre utilisateur.
- **Mots de passe** hachés avec argon2id, jamais stockés ni journalisés en clair.
  Message d'erreur et temps de réponse identiques que le compte existe ou non.
- **Jeton d'accès** JWT HS256 de 60 minutes, signé avec `JWT_SECRET`.
- **Jeton de rafraîchissement** aléatoire, stocké haché, à usage unique (rotation).
  Réutiliser un ancien jeton révoque toutes les sessions de l'utilisateur.
- Secrets uniquement dans les fichiers `.env`, exclus du dépôt par `.gitignore`.

## Structure

```
app/
  main.py               création de l'app, routes, gestion des erreurs
  config.py             variables d'environnement
  db.py                 pool PostgreSQL + transactions « au nom de l'utilisateur »
  deps.py               jeton Bearer -> utilisateur -> dépôts
  errors.py             format d'erreur commun + traduction des erreurs PostgreSQL
  routers/              auth, profile, inventory, stock (/recipes/{id}/consume)
  schemas/              modèles Pydantic = contrat JSON
  repositories/         requêtes SQL (remplaçables par des faux dans les tests)
  services/auth.py      comptes, argon2id, JWT, rotation des sessions
  services/units.py     conversion des unités (kg→g, l→ml…)
tests/                  unitaires (faux dépôts en mémoire)
tests/integration/      bout en bout sur PostgreSQL
```

## Règles pour l'équipe

- **Modifier le schéma = nouveau fichier** `database/migrations/0002_description.sql`.
  Ne jamais modifier une migration déjà fusionnée dans `develop`, ni la base à la main.
- Pour un nouveau module (membres 3 et 4) : créer `app/routers/<module>.py` avec un
  `APIRouter(prefix="/api/v1/...")` et l'inclure dans `main.py`. Pour lire l'inventaire :
  `Depends(get_inventory_repo)`. Pour toute quantité venant du LLM : `normalize_quantity()`.
- Pour une nouvelle table : activer la RLS et écrire les politiques dans la même migration.
