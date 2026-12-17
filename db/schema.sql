-- Database schema for vector layers. Idempotent: safe to run again.
--
-- Two tables cover any number of layers: `layers` holds one row per layer, and
-- `features` holds the objects of every layer, linked by layer_id. 9000 layers
-- means 9000 rows in `layers`, not 9000 tables. Geometry is stored in WGS84
-- (SRID 4326), and its type is left open so that lines and points can be added later.
-- Raw imports from ogr2ogr land in the `staging` schema and are moved into
-- `features` with SQL.
--
-- Apply on the VM:
--   docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}"' < db/schema.sql

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS layers (
    id          serial PRIMARY KEY,
    slug        text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9_-]+$'),
    name        text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('real', 'synthetic')),
    source      text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS features (
    id        bigserial PRIMARY KEY,
    layer_id  integer NOT NULL REFERENCES layers (id) ON DELETE CASCADE,
    props     jsonb NOT NULL DEFAULT '{}',
    geom      geometry(Geometry, 4326) NOT NULL
);

-- GIST is the spatial (R-tree) index behind bbox queries (&&, ST_Intersects);
-- the B-tree on layer_id serves "all objects of layer N".
CREATE INDEX IF NOT EXISTS features_geom_gist ON features USING gist (geom);
CREATE INDEX IF NOT EXISTS features_layer_id_idx ON features (layer_id);
