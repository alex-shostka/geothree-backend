#!/usr/bin/env bash
# Runs one query file from db/queries/ with the host's psql against the project database.
#
# Usage (from anywhere in the repo):
#   db/queries/run.sh 03_bbox_explain                  # name without .sql, or a path
#   db/queries/run.sh 03_bbox_explain -v slug=syn-00001 # override a query parameter
#
# Every file declares its parameters with defaults at the top (psql variables), so it runs as is;
# extra arguments go straight to psql. Credentials come from .env in the project root.
set -euo pipefail
cd "$(dirname "$0")/../.."

file=$1; shift
[ -f "$file" ] || file="db/queries/${file%.sql}.sql"

set -a; . ./.env; set +a
export PGHOST="${PGHOST:-localhost}" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD"
export PGDATABASE="$POSTGRES_DB"

psql -X -P pager=off -v ON_ERROR_STOP=1 "$@" -f "$file"
