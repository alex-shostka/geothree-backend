#!/usr/bin/env bash
# Runs one query file from db/queries/ inside the db container.
#
# Usage (from anywhere in the repo):
#   db/queries/run.sh 03_bbox_explain                  # name without .sql, or a path
#   db/queries/run.sh 03_bbox_explain -v slug=syn-00001 # override a query parameter
#
# Every file declares its parameters with defaults at the top (psql variables), so it runs as is;
# extra arguments go straight to psql. Credentials come from the container's own environment (.env).
set -euo pipefail
cd "$(dirname "$0")/../.."

file=$1; shift
[ -f "$file" ] || file="db/queries/${file%.sql}.sql"

docker compose exec -T db sh -c \
  'psql -X -P pager=off -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}" "$@"' \
  _ "$@" < "$file"
