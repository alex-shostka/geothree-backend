#!/usr/bin/env bash
# Loads Amsterdam district boundaries from the municipal "gebieden" register into PostGIS.
#
# For each layer, ogr2ogr reads the city's WFS (RD New, EPSG:28992), reprojects it to
# WGS84, linearises curved edges into plain multipolygons and writes the raw result
# to staging.ams_<layer>. Then staging_to_features.sql registers the layer in `layers`
# and replaces its rows in `features`. Running the script again refreshes the data.
#
# Runs on the VM, from any directory: it reads .env from the project root and connects to
# the host's PostgreSQL on localhost:5432. Needs gdal-bin and the psql client on the host.
# OGR_PG_ENABLE_METADATA=NO stops GDAL from creating its metadata table and event trigger,
# which needs a superuser; the owner role is not one.
#
#   db/load/amsterdam_gebieden.sh                         # stadsdelen ggwgebieden wijken buurten
#   db/load/amsterdam_gebieden.sh bouwblokken             # only the layers named

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

set -a; . ./.env; set +a
export PGHOST="${PGHOST:-localhost}" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD"
export PGDATABASE="${POSTGRES_DB:-$POSTGRES_USER}"

WFS="WFS:https://api.data.amsterdam.nl/v1/wfs/gebieden/"
LAYERS=("$@")
[ ${#LAYERS[@]} -eq 0 ] && LAYERS=(stadsdelen ggwgebieden wijken buurten)

for layer in "${LAYERS[@]}"; do
  echo "== $layer"
  ogr2ogr --config OGR_PG_ENABLE_METADATA NO -f PostgreSQL "PG:dbname=$PGDATABASE" "$WFS" "app:$layer" \
    -nln "staging.ams_$layer" -overwrite \
    -t_srs EPSG:4326 -nlt MULTIPOLYGON -lco GEOMETRY_NAME=geom

  psql -X -q -v ON_ERROR_STOP=1 -v layer="$layer" -v title="Amsterdam $layer" \
    -f db/load/staging_to_features.sql
done
