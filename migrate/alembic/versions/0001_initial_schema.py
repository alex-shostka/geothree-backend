"""initial schema

Two tables cover any number of layers: `layers` holds one row per layer, and `features` holds the
objects of every layer, linked by layer_id (9000 layers = 9000 rows in `layers`, not 9000 tables).
Geometry is stored in WGS84 (SRID 4326) with an open type, so lines and points fit too. Raw imports
from ogr2ogr land in the `staging` schema and are moved into `features` with SQL (db/load/).
GIST serves bbox queries (&&, ST_Intersects); the B-tree on layer_id serves "all objects of layer N".

This is the baseline: it replaces the hand-applied db/schema.sql. On a database that already has
these tables, mark it as applied without running it: `alembic stamp 0001`.

downgrade() drops what upgrade() created, `features` first because it references `layers`.
The staging schema is dropped with its contents (raw imports, reproducible by the loader). The postgis
extension is kept: the postgis image installs it on its own, and dropping it would break any other
object that uses geometry.

Revision ID: 0001
Revises:
Create Date: 2026-12-18 22:10:41.963885

"""
from typing import Sequence, Union

from alembic import op


revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE SCHEMA staging")

    op.execute("""
        CREATE TABLE layers (
            id          serial PRIMARY KEY,
            slug        text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9_-]+$'),
            name        text NOT NULL,
            kind        text NOT NULL CHECK (kind IN ('real', 'synthetic')),
            source      text,
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE features (
            id        bigserial PRIMARY KEY,
            layer_id  integer NOT NULL REFERENCES layers (id) ON DELETE CASCADE,
            props     jsonb NOT NULL DEFAULT '{}',
            geom      geometry(Geometry, 4326) NOT NULL
        )
    """)

    op.execute("CREATE INDEX features_geom_gist ON features USING gist (geom)")
    op.execute("CREATE INDEX features_layer_id_idx ON features (layer_id)")


def downgrade() -> None:
    op.execute("DROP TABLE features")
    op.execute("DROP TABLE layers")
    op.execute("DROP SCHEMA staging CASCADE")
