#!/usr/bin/env bash
# Exécuté automatiquement par l'image postgres au PREMIER démarrage du conteneur
# (volume vide). Applique les migrations dans l'ordre, active le compte de l'API,
# puis charge les données de démonstration.
#
# Pour repartir de zéro (après une nouvelle migration par exemple) :
#   docker compose down -v && docker compose up -d
set -eo pipefail

MIGRATIONS_DIR="${MIGRATIONS_DIR:-/migrations}"
SEED_FILE="${SEED_FILE:-/seed/seed.sql}"
API_DB_PASSWORD="${API_DB_PASSWORD:?API_DB_PASSWORD doit être défini}"

psql_admin() {
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" "$@"
}

for migration in "$MIGRATIONS_DIR"/*.sql; do
    echo "[fridgewise] migration : $(basename "$migration")"
    psql_admin -q -f "$migration"
done

echo "[fridgewise] activation du rôle fridgewise_api"
psql_admin -q -v api_password="$API_DB_PASSWORD" <<'SQL'
alter role fridgewise_api login password :'api_password';
grant connect on database :"DBNAME" to fridgewise_api;
SQL

if [ -f "$SEED_FILE" ]; then
    echo "[fridgewise] données de démonstration"
    psql_admin -q -f "$SEED_FILE"
fi

echo "[fridgewise] base prête"
