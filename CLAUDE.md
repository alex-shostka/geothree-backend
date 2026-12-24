# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Backend for the **GEO Three Scene** frontend, built as a learning project: the owner wants to write, deploy and operate it themselves, covering as many technologies as possible, on free hosting only. When choosing between approaches, explain the trade-off rather than silently picking one. The owner writes in Russian.

The frontend scene is centred on **Amsterdam**, so real data layers should come from there.

**Workflow:** this checkout only holds code. Everything runs on the VM, where the owner types commands by hand: files reach it through git (pushed from here, pulled on the VM). Work in small steps: give exact VM commands, explain them, and wait for the pasted output before going on.

The stack runs with Docker Compose on a Linux host. It currently runs on a local Ubuntu Server VM; the planned target is Oracle Cloud Always Free, **arm64** (A1.Flex, 2 OCPU / 12 GB), so any new image or dependency must have an arm64 build.

## Layout and how the pieces connect

PostgreSQL 18 + PostGIS 3.6 runs **natively on the host**, not in Docker: cluster `18/geothree` (service `postgresql@18-geothree`, config `/etc/postgresql/18/geothree/`, log `/var/log/postgresql/postgresql-18-geothree.log`). Naming: everything of the project has the `geothree` prefix. Databases: `geothree` (main), later `geothree_test`. Roles: `postgres` (superuser, only via `sudo -u postgres`, no password), `geothree_owner` (owns the DB; migrations, loaders, generator), `geothree_app` (DML on the layer tables; the API) and `geothree_readonly` (SELECT); grants come from migration 0002, the roles themselves are created by `postgres`. The PostGIS extension is created by `postgres`, since the owner is not a superuser. Credentials for the owner come from `.env` (`POSTGRES_USER/PASSWORD/DB`; gitignored, create it by hand on each host). Containers reach the host as `host.docker.internal:5432`; `pg_hba.conf` allows that only from the compose network's pinned subnet `172.30.0.0/24`.

`docker-compose.yml` defines these services:

- `portainer`: Docker GUI on port 9443.
- `api`: the layers API, built from `api/` (FastAPI + psycopg async pool, plain SQL), host port 8001. Connects as `geothree_app`; settings from `API_*` variables, DB from `PG*`. `/health` (liveness), `/health/db` (readiness).
- `tiles`: It is built from `tiles/` (Dockerfile → `uvicorn app.main:app` on port 8000).

`tiles/app/main.py` is a single-file FastAPI raster tile server:
- Tiles are **raster PNG in XYZ scheme** (not MVT), read from `TILES_DIR/{layer}/{z}/{x}/{y}.png`. In compose, the host directory `/srv/tiles` is mounted read-only as `/data/tiles`. The tiles are not in git; on a new host they are copied over with rsync.
- A layer is any subdirectory of `TILES_DIR`. `/layers` derives min/max zoom from the numeric subfolder names.
- A missing tile returns a generated transparent 256×256 PNG with status 200, not a 404. The frontend relies on this.
- Layer names are validated against `^[a-z0-9_-]+$`, and x/y are range-checked against `2**z`. This is the path-traversal guard; keep it when you add routes.
- `CORS_ORIGINS` (comma-separated) and `TILES_DIR` are set through environment variables in compose.

Layer data lives in PostGIS. The schema is managed by Alembic migrations in `migrate/` (plain SQL through `op.execute`, no ORM models; connection from the `PG*` variables in `alembic/env.py`), run as the compose service `migrate` under the `tools` profile: `docker compose run --rm --build migrate upgrade head`. Never edit an applied migration; add a new one (`alembic revision -m ... --rev-id NNNN`, from `migrate/` with its local `.venv`). The schema defines `layers` (one row per layer) and `features` (all objects, `layer_id`, `props jsonb`, geometry in EPSG:4326). Loaders in `db/load/` run on the VM host: ogr2ogr writes raw data to the `staging` schema, then SQL moves it into `features`. Amsterdam districts come from the city's WFS (`api.data.amsterdam.nl/v1/wfs/gebieden/`, RD New EPSG:28992, curved geometries). Synthetic layers for scale tests (`kind = 'synthetic'`, slugs `syn-NNNNN`) come from `generator/generate.py` (Shapely tessellations clipped to the city, written with COPY). It runs as the compose service `generator` under the `tools` profile: `docker compose run --rm generator --layers N --seed S [--reset]`. Reusable diagnostic queries live in `db/queries/` (numbered `.sql` files, parameters as psql variables with defaults declared via `\if :{?var}`); run them with `db/queries/run.sh <name> [-v var=value]`.

Host gotcha: when systemd-networkd restarts on Ubuntu, it removes addresses from Docker's `br-*` bridges. Ports still accept connections but then hang or close, and `docker-proxy` looks healthy. `sudo systemctl restart docker` restores them.

## Code comments

Write comments and docs (`docs/`, README) in English. Prefer one block comment at the top of a file or section that explains what it is and how it works; don't comment line by line.

## Commands

```bash
docker compose up -d --build tiles   # rebuild and restart the tile server after code changes
docker compose logs -f tiles
psql -h localhost -U geothree_owner -d geothree   # on the VM; password from ~/.pgpass
sudo -u postgres psql -d geothree                 # superuser, for roles, extensions, server settings

# run the tile server without Docker (from tiles/)
pip install -r requirements.txt
TILES_DIR=/path/to/tiles uvicorn app.main:app --reload
```

There are no tests, linter config or CI yet.

## Project notes

`docs/notes.md` is the owner's living project log: environment, what's done, solved problems, the Oracle migration checklist. `docs/plan.md` holds the order of steps and their status, and maps every item of the **Fullstack** square of the owner's competency map to tasks in this project. The Software Engineer (Geospatial) square is out of scope: no Martin, GeoServer, MVT or geometry research beyond what the API needs. Update both when a step is finished or a new problem is solved; don't mark the competency map itself unless asked.

## Roadmap context

The plan is in `docs/plan.md`: layers API on FastAPI, Terraform/Ansible and the move to Oracle Cloud (bind 5432/5050/9443 to localhost, only 22/80/443 public), HTTPS and CI/CD, tenants and permissions (a Django admin service issues JWTs), Redis, event-driven jobs (RabbitMQ, Python workers, MinIO), live data (Python simulator, Kafka, TimescaleDB, Node.js WebSocket + GraphQL gateway), observability, k3s, AWS serverless. Java, C#, Go, PHP and C++ are put off: the owner studies them separately later, so write new services in Python (Node.js only for the realtime gateway). 12 GB on Oracle is not enough for everything at once, so heavy services go under compose profiles. Oracle reclaims instances that stay idle for 7 days, so recurring load should be real work (cron jobs, tests), not a dummy load generator.
