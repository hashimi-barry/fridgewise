"""Régénère tests/contract/openapi.json depuis le backend FastAPI du membre 2.

À lancer depuis la racine du dépôt commun, avec l'environnement Python du backend
(aucune base de données n'est nécessaire, seulement les dépendances du backend) :

    python frontend/scripts/update_openapi_snapshot.py

Puis relancer les tests du frontend : tout écart de contrat apparaît dans
tests/test_contracts.py.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
SNAPSHOT = ROOT / "frontend" / "tests" / "contract" / "openapi.json"


def main() -> int:
    if not (BACKEND / "app" / "main.py").is_file():
        print(f"Backend introuvable : {BACKEND}", file=sys.stderr)
        return 1
    # Valeurs factices : la génération du schéma n'ouvre aucune connexion.
    os.environ.setdefault("DATABASE_URL", "postgresql://snapshot:snapshot@localhost:1/snapshot")
    os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
    sys.path.insert(0, str(BACKEND))
    from app.main import app  # noqa: PLC0415 - import après la configuration

    spec = app.openapi()
    SNAPSHOT.write_text(
        json.dumps(spec, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Instantané mis à jour : {SNAPSHOT.relative_to(ROOT)} ({len(spec['paths'])} routes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
