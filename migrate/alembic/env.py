"""Alembic environment: runs on every alembic command and connects the migrations to the database.

The connection comes from the libpq-style variables PGHOST, PGUSER, PGPASSWORD and PGDATABASE (set by
docker compose, the same ones the generator uses), so no credentials live in alembic.ini.
Migrations are plain SQL (op.execute), there are no SQLAlchemy models, so target_metadata stays None
and autogenerate is not used.

Online mode (the usual one) opens one connection and applies the pending migrations in a transaction.
Offline mode (`alembic upgrade head --sql`) does not connect and prints the SQL instead.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def database_url() -> URL:
    # URL.create escapes special characters in the password, unlike string formatting.
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        host=os.environ.get("PGHOST", "localhost"),
        database=os.environ["PGDATABASE"],
    )


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(database_url(), poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
