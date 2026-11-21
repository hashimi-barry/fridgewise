# FridgeWise — Backend (FastAPI) · Module inventaire et base de données

## 1. Créer la base Supabase (une seule fois, par le membre 2)

1. Créer un projet sur https://supabase.com (région Canada si disponible).
2. **SQL Editor** → coller et exécuter `database/migrations/0001_init.sql`.
3. **Authentication > Providers > Email** : pendant le développement, désactiver « Confirm email » pour tester plus vite (à décider en équipe).
4. **Project Settings > API** : copier l'URL du projet et la clé **anon / publishable**.
   Ne jamais partager ni commiter la clé `service_role`.
5. Optionnel : créer le compte `demo@fridgewise.dev`, puis exécuter `database/seed.sql`.

## 2. Lancer l'API

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # puis remplir SUPABASE_URL et SUPABASE_ANON_KEY
uvicorn app.main:app --reload
```

Swagger : http://localhost:8000/docs → `POST /api/v1/auth/login`, copier `access_token`,
bouton **Authorize**, puis tester `/api/v1/inventory`.

## 3. Tests

```bash
pytest -q
```

Les tests n'ont pas besoin de Supabase : ils remplacent les dépôts par des versions en
mémoire (`tests/conftest.py`). Les autres membres peuvent réutiliser ces faux dépôts.

## Structure

```
app/
  main.py               création de l'app, routes, gestion des erreurs
  config.py             variables d'environnement
  deps.py               auth (jeton Bearer) + client PostgREST avec le jeton de l'utilisateur
  errors.py             format d'erreur commun + traduction des erreurs PostgreSQL
  routers/              auth, profile, inventory, stock (/recipes/{id}/consume)
  schemas/              modèles Pydantic = contrat JSON
  repositories/         accès Supabase (remplaçables dans les tests)
  services/units.py     conversion des unités (kg→g, l→ml…)
```

## Ajouter un module (membres 3 et 4)

Créer `app/routers/<module>.py` avec un `APIRouter(prefix="/api/v1/...")`, puis l'inclure
dans `main.py`. Pour lire l'inventaire : `Depends(get_inventory_repo)`. Pour toute quantité
venant du LLM : passer par `normalize_quantity()`, jamais de conversion à la main.
