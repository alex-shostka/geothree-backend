"""grants for the app and readonly roles

Least privilege: the API connects as geothree_app, which may read and change rows of the layer tables
but cannot alter the schema; geothree_readonly may only read them (pgAdmin, experiments). Both roles
are cluster-wide, so they are created once per server by the superuser, like the database itself
(docs/notes.md, "Database server"); this migration only grants rights inside the database.

Tables are granted by name, not with ALL TABLES IN SCHEMA public: that would also cover
alembic_version and the PostGIS table spatial_ref_sys, which the owner does not own. Every later
migration that adds a table grants on it explicitly. USAGE on the sequences lets the app INSERT
(serial ids). CONNECT is taken away from PUBLIC, so only the project roles can open the database.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-24 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = "layers, features"
SEQUENCES = "layers_id_seq, features_id_seq"


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', current_database());
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO geothree_app, geothree_readonly', current_database());
        END $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO geothree_app, geothree_readonly")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLES} TO geothree_app")
    op.execute(f"GRANT USAGE ON SEQUENCE {SEQUENCES} TO geothree_app")
    op.execute(f"GRANT SELECT ON {TABLES} TO geothree_readonly")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON {TABLES} FROM geothree_app, geothree_readonly")
    op.execute(f"REVOKE ALL ON SEQUENCE {SEQUENCES} FROM geothree_app")
    op.execute("REVOKE USAGE ON SCHEMA public FROM geothree_app, geothree_readonly")
    op.execute("""
        DO $$ BEGIN
            EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM geothree_app, geothree_readonly', current_database());
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO PUBLIC', current_database());
        END $$
    """)
