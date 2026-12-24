# geothree-backend — project notes

A learning backend for the **GEO Three Scene** frontend (the scene is centred on Amsterdam). The goal is to
go through the fullstack path myself (write it, deploy it, run it) and cover as many technologies from the
competency map as possible: the Fullstack square only (see [plan.md](plan.md)). Hosting must be free.

Repository: `git@github.com:alex-shostka/geothree-backend.git` (private), branch `master`.
Code is written on the Mac and everything runs on the VM; changes get there with `git pull`.

## Environment

### Local VM
- VMware Fusion on the Mac, **Ubuntu Server 26.04**, LAN IP `172.16.33.147`.
- Docker + Docker Compose, user `alex` in the `docker` group.
- IPv6 disabled through sysctl (`/etc/sysctl.d/99-disable-ipv6.conf`).
- systemd-networkd leaves Docker interfaces alone: `/etc/systemd/network/10-docker-unmanaged.network`
  and `/etc/systemd/networkd.conf.d/10-docker.conf` (see "Solved problems").
- `gdal-bin` installed on the host (the data loader needs it).
- PostgreSQL 18 + PostGIS 3.6 installed natively from Ubuntu packages (see "Database server").

### Database server (native, cluster `18/geothree`)
Moved out of Docker on 2026-12-24: with the database in a container it was hard to see the server's
files, logs and processes. Now it is a normal Ubuntu service.
- Packages: `postgresql` (18.7) and `postgresql-18-postgis-3` (PostGIS 3.6.2, GEOS 3.14.1, PROJ 9.7.1).
- Cluster renamed from `main`: `sudo pg_renamecluster 18 main geothree`. Service `postgresql@18-geothree`,
  config `/etc/postgresql/18/geothree/`, data `/var/lib/postgresql/18/geothree`,
  log `/var/log/postgresql/postgresql-18-geothree.log`. Inspect with `pg_lsclusters`.
- Naming: everything of the project starts with `geothree`. Roles belong to the whole cluster, so the
  prefix keeps them apart from anything else on the server; each cluster has its own roles.

  | Role | Rights | Used by |
  |---|---|---|
  | `postgres` | superuser, peer login only (`sudo -u postgres psql`), no password | admin tasks |
  | `geothree_owner` | owns database `geothree` | migrations, loader, generator, `run.sh` |
  | `geothree_app` | SELECT/INSERT/UPDATE/DELETE on `layers`, `features` | the API |
  | `geothree_readonly` | SELECT on `layers`, `features` | pgAdmin, experiments |

  Databases: `geothree`, later `geothree_test` (pytest). The PostGIS extension is created by `postgres`
  (`CREATE EXTENSION postgis` needs a superuser), so migration 0001's `IF NOT EXISTS` is a no-op here.
- Setup on a new host:
  ```bash
  sudo apt install postgresql postgresql-18-postgis-3
  sudo pg_renamecluster 18 main geothree
  sudo -u postgres createuser --pwprompt geothree_owner
  sudo -u postgres createdb --owner geothree_owner geothree
  sudo -u postgres psql -d geothree -c "CREATE EXTENSION postgis;"
  echo "listen_addresses = '*'" | sudo tee /etc/postgresql/18/geothree/conf.d/geothree.conf
  echo "host    /^geothree      /^geothree_     172.30.0.0/24           scram-sha-256" | sudo tee -a /etc/postgresql/18/geothree/pg_hba.conf
  sudo pg_ctlcluster 18 geothree restart
  ```
  then the API roles (grants come from migration 0002, which fails if a role is missing):
  ```bash
  sudo -u postgres createuser geothree_app
  sudo -u postgres createuser geothree_readonly
  P=$(openssl rand -hex 16); sudo -u postgres psql -X -q -c "ALTER ROLE geothree_app PASSWORD '$P';"
  echo "GEOTHREE_APP_PASSWORD=$P" >> .env   # same for readonly into ~/.pgpass; unset P
  ```
  plus `~/.pgpass` (`localhost:5432:*:geothree_owner:<password>`, mode 600) so host psql needs no password,
  and `export PGHOST=localhost PGUSER=geothree_owner PGDATABASE=geothree` in `~/.bashrc`.
- Migration 0002 grants by table name (not `ALL TABLES`, which would hit `alembic_version` and
  `spatial_ref_sys`) and revokes `CONNECT` on the database from `PUBLIC`. Checked: readonly can
  `SELECT` but `CREATE TABLE` fails with `permission denied for schema public`; `\dp layers` shows
  `geothree_app=arwd`, `geothree_readonly=r`.
- Access from containers: compose pins the default network to `172.30.0.0/24`; containers connect to
  `host.docker.internal` (`extra_hosts: host-gateway`, i.e. the `docker0` address `172.17.0.1`). The
  server listens on all interfaces, and `pg_hba.conf` lets in only `geothree*` roles to `geothree*`
  databases (regex entries, PostgreSQL 16+) from that subnet, with a password. Check how the server
  parsed the file with `SELECT * FROM pg_hba_file_rules;` (the `error` column).
- Rebuilt from scratch: `migrate upgrade head` → loader → generator. Real layers match the Docker database
  exactly. The old Docker volume `pgdata` is kept until the new setup has been in use for a while.

### Services (`docker-compose.yml`)
| Service | Image / build | Purpose |
|---|---|---|
| `portainer` | `portainer/portainer-ce:lts` | Docker GUI, port `9443` |
| `tiles` | `./tiles` | FastAPI raster tile server, port `8000` |
| `generator` | `./generator`, profile `tools` | Synthetic layer generator, run on demand |
| `migrate` | `./migrate`, profile `tools` | Alembic schema migrations, run on demand |
| `pgadmin` | `dpage/pgadmin4`, profile `tools` | Web UI for the DB with a map view, port `5050` |

Secrets live in `.env` (gitignored): `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD`.

## Done

### Tile server (`tiles/app/main.py`)
- `GET /health`, `GET /layers` (folders in `/data/tiles`), `GET /tiles/{layer}/{z}/{x}/{y}.png` (XYZ).
- A missing tile returns a transparent PNG with status 200, so the frontend never gets a 404.
- CORS, `Cache-Control`.
- Tiles are **raster PNGs** on the VM in `/srv/tiles/basemap/{z}/{x}/{y}.png`, mounted as `/srv/tiles:/data/tiles:ro`.

### Layer database (Alembic migrations in `migrate/`)
- `layers`: one row per layer (`slug`, `name`, `kind` = `real` / `synthetic`, `source`).
- `features`: the objects of all layers in one table: `layer_id`, `props jsonb`, `geom geometry(Geometry, 4326)`.
- Indexes: GIST on `geom`, B-tree on `layer_id`. The `staging` schema holds raw imports.
- Only the `postgis` extension (the old Docker image also brought `postgis_tiger_geocoder` and others).
- Migrations: `0001_initial_schema` is the baseline that replaced the hand-applied `db/schema.sql`.
  Checked on an empty test database (`upgrade` → `downgrade base` → `upgrade`), then compared with the
  live schema via `pg_dump -s`. The only difference was `ALTER TABLE features CLUSTER ON features_geom_gist`,
  left by the CLUSTER experiment: schema drift that happened outside migrations. It is kept out of the
  migrations on purpose (physical order is an operational choice, decided with the API).
  The Docker database was attached with `alembic stamp 0001`; the native database was created by
  `upgrade head` from empty.

### Real data: Amsterdam districts (`db/load/`)
- Source: the WFS of the city's district register, `https://api.data.amsterdam.nl/v1/wfs/gebieden/`.
  Coordinates in RD New (EPSG:28992); boundaries contain arcs (`Curve Polygon`).
- `db/load/amsterdam_gebieden.sh`: `ogr2ogr` → `staging.ams_<layer>` (reprojected to 4326, arcs turned
  into segments by `-nlt MULTIPOLYGON`) → `staging_to_features.sql` moves the rows into `features`.
  Running it again refreshes the data.
- Loaded (slug → features): `ams-stadsdelen` 9, `ams-ggwgebieden` 25, `ams-wijken` 110, `ams-buurten` 518.
  `bouwblokken` (thousands of city blocks) is not loaded yet; the WFS serves it slowly.
- Observations:
  - stadsdelen, wijken and buurten each cover 243.7 km²; ggw areas cover 214.7 km² because they leave
    out Westpoort (the port, 29.0 km²);
  - codes are nested: stadsdeel `A` → wijk `AD` → buurt `AD05`, so the parent can be found by prefix;
  - topology survived the reprojection: neighbouring districts satisfy `ST_Touches` with zero overlap;
  - no invalid geometries.
- Why not OSM: Dutch OSM has no stadsdelen (admin_level 9) and hardly any wijken or buurten;
  level 10 there means settlements (woonplaatsen).

### Synthetic data (`generator/generate.py`)
- Layers `syn-NNNNN` (`kind = 'synthetic'`): squares, hexagons or Voronoi cells clipped to the city
  boundary, with a random cell size. Written with `COPY`.
- `docker compose run --rm generator --layers N --features M --seed S [--reset]`.
- Loaded: 1000 synthetic layers (`--reset --layers 1000 --seed 1`), 138 645 features; 1000 layers in 21 s
  (~6500 features/s) on the VM. On the native server: 138 312 features in 12.9 s.
- **The same seed did not give the same data.** The boundary still had 8384 points, but simplification
  gave 274 points instead of 276, and 333 fewer features came out. The generator image was rebuilt and
  pip installed newer wheels within `shapely==2.1.*` / `numpy==2.*` (Shapely bundles its own GEOS).
  A seed makes a run repeatable only together with exact dependency versions (a lock file).
- A freshly loaded table has a bigger GIST index: 7360 kB vs 5000 kB after `CLUSTER` in the Docker
  database. Rows arrive in random spatial order, index pages split and stay partly empty; `CLUSTER` or
  `REINDEX` rebuilds the index compactly.
- Why the city boundary is simplified (25 m) before clipping: the first version clipped cells to the
  detailed outline. Edge cells were 46% of the features but carried 136 points on average (max 2112)
  instead of 7, i.e. 92% of the geometry volume: the table was 134 MB (179 MB total). With the boundary
  simplified from 8384 to 276 points, edge cells drop to 11% with 17 points on average (max 71), the
  table shrinks to 38 MB (48 MB total), and generation is 3x faster. Lesson: one detailed edge copied
  into thousands of objects dominates storage; at ~7 points per polygon, row overhead and `props` weigh
  about as much as the geometry itself (24 MB of geometry in a 38 MB table).

### First measurements (1004 layers, 139 780 features, before the boundary fix)
- Sizes: table 134 MB, GIST index 7.4 MB, everything with TOAST and indexes 179 MB.
- Screen-sized bbox around Centrum (`geom && ST_MakeEnvelope(4.880, 52.365, 4.905, 52.380, 4326)`), all layers:
  5012 features. With GIST (bitmap index scan): **16 ms**, 2.9k pages. Full scan (index disabled):
  **85 ms**, 25k pages, 134 768 rows thrown away. The gap grows with the table: a full scan is linear in
  table size, while the index cost follows the result size.
- Same bbox, one layer: the planner picks the `layer_id` B-tree over GIST (a layer has only ~140 rows,
  filtering them by bbox is cheaper): **0.5 ms**.
- The planner estimated 1194 rows for the bbox but got 5012: geometry statistics are rough.
- The real problem for the frontend is the result size: 5 features per layer per screen × 1000 layers =
  5000 objects; at 9000 layers that is ~45 000. Showing "everything" needs tiles, aggregation or limits.

### Layers API (`api/`, port 8001)
- FastAPI + psycopg 3 async pool (`psycopg_pool.AsyncConnectionPool`, 1–10 connections, plain SQL, no ORM).
  The pool reads the `PG*` variables; settings with the `API_` prefix (pydantic-settings). The pool is
  opened in the app's lifespan and pings a connection before lending it (`check_connection`).
- Connects as `geothree_app`; its sessions show up in `pg_stat_activity` as `application_name = geothree-api`.
- `/health` = liveness (process alive), `/health/db` = readiness (a query through the pool, 503 on error,
  waits at most 5 s for a connection instead of the pool's default 30 s).

### Saved queries (`db/queries/`)
- Numbered `.sql` files with a header comment, parameters as psql variables with defaults;
  run with `db/queries/run.sh <name> [-v var=value]`: overview, storage, bbox EXPLAIN, district lookup,
  layer peek.

### Cache and physical order (1004 layers, 139 307 features, 38 MB table, `03_bbox_explain`)
Same Centrum bbox, 4982 features. A = all layers via GIST, B = one layer, C = full scan.

| | A cold | A warm | B warm | C |
|---|---|---|---|---|
| Insertion order (after `VACUUM FULL`) | 272 ms, 1308 pages from disk | **6.9 ms** | **0.13 ms**, 15 pages | 48–58 ms |
| After `CLUSTER features USING features_geom_gist` (4 s) | 8.2 ms | **3.0 ms** | 1.3 ms, 108 pages | 34–40 ms |

- **Cold cache dominates.** Right after `VACUUM FULL` nothing was in memory: the index plan took 272 ms
  and lost to the full scan. A second run (all `shared hit`) took 6.9 ms.
- **Rows of one screen were scattered.** The generator writes layer by layer and every layer covers the
  whole city, so 4982 rows lay on 1507 different pages: the index read a third of the table, in random
  order. `CLUSTER` rewrote the table in GIST order: 410 pages, cold run 33x faster, warm 2.3x.
- **The price is paid by the per-layer query.** After `CLUSTER` a layer's 200 rows are spread over the
  file; the planner noticed (correlation of `layer_id` dropped) and switched B to `BitmapAnd` of both
  indexes: 9 heap pages but ~100 index pages, 10x slower (still ~1 ms). Physical order can favour only
  one access pattern; choose it after the API's main query is known. Options: `CLUSTER` by `layer_id`,
  or a composite GiST index `(layer_id, geom)` with `btree_gist`.
- `CLUSTER` is one-off: new rows are appended unordered, so it has to be repeated (a nightly cron job,
  which is also real load against Oracle's idle reclamation). It locks the table while it runs.
- **A full scan never warms the cache.** A table larger than 1/4 of `shared_buffers` (128 MB default →
  32 MB) is scanned through a 256 KB ring buffer, so C keeps reading ~2600–4100 pages (from the Linux page
  cache, hence tens of ms, not hundreds). Only index pages stay in PostgreSQL's memory.
- **A new connection costs ~17 ms of planning.** Every `run.sh` call is a new backend that loads table,
  type and PostGIS function metadata again (`Planning: Buffers: shared hit=140`); the second query in the
  same session plans in 0.4 ms. The API must keep a connection pool.
- The planner still expects ~1200 rows for this bbox and gets 4982: geometry statistics are rough.

## Technologies in the project
Python, FastAPI, Uvicorn, Shapely, NumPy, psycopg 3, Docker, Docker Compose (profiles), PostgreSQL 18
(native cluster, roles, `pg_hba.conf`), PostGIS 3.6, Alembic, GDAL/OGR (`ogr2ogr`, WFS driver), OGC WFS, coordinate reference systems (RD New → WGS84),
Portainer, Linux (Ubuntu Server, sysctl, systemd-networkd, users and groups), Git + GitHub over SSH,
XYZ tiling, CORS, HTTP caching.

## Solved problems
- No network / timeouts → IPv6 disabled (sysctl).
- `permission denied` on docker.sock → add the user to the `docker` group and log in again.
- Portainer asks for a setup token → `docker logs portainer | grep -i token`.
- The `tiles` build failed → the `tiles/app` folder was missing.
- `psql` "hangs" → it's the pager, quit with `q`; in commands use `psql -P pager=off`.
- `git push`: `src refspec main does not match any` → there was no commit yet / the branch had another name.
- Overpass API answered `406 Not Acceptable` → it needs a custom User-Agent: `curl -A "geothree-backend/0.1"`.
- Container ports (5432, 8000) accept a connection that then drops or hangs, while `docker-proxy` looks
  healthy → the Docker bridge `br-…` lost its IP address. Cause: when systemd-networkd restarts, it removes
  "foreign" addresses and routes. Quick fix: `sudo systemctl restart docker`. Permanent fix: exclude
  Docker interfaces from networkd:
  ```bash
  printf '[Match]\nName=docker* br-* veth*\n\n[Link]\nUnmanaged=yes\n' | sudo tee /etc/systemd/network/10-docker-unmanaged.network
  sudo mkdir -p /etc/systemd/networkd.conf.d
  printf '[Network]\nManageForeignRoutes=no\nManageForeignRoutingPolicyRules=no\n' | sudo tee /etc/systemd/networkd.conf.d/10-docker.conf
  sudo systemctl restart systemd-networkd && sudo systemctl restart docker
  ```
- Container → host Postgres: `no pg_hba.conf entry for host "172.18.0.5"` → the network kept its old subnet.
  `docker compose down` skipped pgadmin (profile `tools`), which still held the network, so it was not
  recreated. Fix: `docker compose --profile tools down --remove-orphans`, then `up -d`.
- `psql` as `alex` → `role "alex" does not exist`: without `-U` psql uses the Linux user name. Pass
  `-U geothree_owner`, or set `PGHOST`, `PGUSER`, `PGDATABASE` in `~/.bashrc`.
- Migration 0002 failed with `role "geothree_app" does not exist` → roles are created by `postgres` before
  the migration. Nothing was half-applied: PostgreSQL runs DDL inside the transaction, so it rolled back.
- API pool: `password authentication failed for user "geothree_app"` → the password in `.env` differed from
  the role's (typo at the prompt). Generate it once and write it to both places
  (`openssl rand -hex 16` → `ALTER ROLE ... PASSWORD` and `.env`), then `docker compose up -d --force-recreate api`
  (plain `up -d` does not restart a running container, so it would keep the old environment).
- ogr2ogr: `User lacks super user privilege to be able to create event trigger` → GDAL tries to set up
  its metadata table; harmless, silenced with `--config OGR_PG_ENABLE_METADATA NO`.

## Next

The order of steps and their status live in [plan.md](plan.md). This section keeps the details.

### Move to Oracle Cloud Always Free
- Account: a tenancy name without personal data (option: `geothreelab`), region **Singapore**
  (`ap-singapore-1`), fallback Tokyo. The region cannot be changed later.
- Machine: `VM.Standard.A1.Flex` (Arm), **2 OCPU / 12 GB**, the whole free allowance since 2026-06-15
  (it used to be 4/24; check again before creating). Ubuntu LTS for aarch64. Boot volume ~150 GB
  (200 GB limit in total). The **Always Free-eligible** label is required; disk Balanced (10 VPU).
- During the 30-day trial, create only Always Free resources.
- Network: only `22`, `80`, `443` open to the outside. Portainer (`9443`) and PostgreSQL (`5432`) over an SSH
  tunnel; bind Portainer and pgAdmin to `127.0.0.1` in compose, because Docker bypasses ufw. PostgreSQL is
  native and listens on all interfaces: keep 5432 closed in the cloud security list and in ufw (allow
  only the compose subnet), `pg_hba.conf` is the second line of defence.
- arm64: PostgreSQL and PostGIS come from Ubuntu packages, which exist for arm64. The Python services and
  Portainer are fine.
- Apply the Docker exclusion for systemd-networkd right away (see "Solved problems").
- Migration: database server setup (see "Database server") → `git clone` → create `.env` by hand →
  `rsync` tiles to `/srv/tiles` → `docker compose up -d` → `docker compose run --rm --build migrate upgrade head`
  → `db/load/amsterdam_gebieden.sh` → generator.
- Add `.env.example` (variable names without values) and move `CORS_ORIGINS` into `.env`.

### Guard against idle reclamation
Oracle stops the machine if for 7 days in a row **all three** metrics stay below 20%: CPU (p95), network
and memory. Keeping one of them above the threshold is enough, and CPU p95 is the easiest (above 20% for
at least ~5% of the time, ≈ 8 h a week).
- Useful work on cron: `VACUUM ANALYZE`, tile generation (GDAL), tests, API load tests.
- No dummy load generators (lookbusy and the like).
- Watch the mailbox: the warning arrives a week in advance.

### HTTPS and access for the frontend
- Caddy (or nginx) in front of FastAPI / Martin / GeoServer, automatic HTTPS.
- Free DNS (e.g. DuckDNS) so the API has a stable address.

### Backups (outside Oracle)
- Scheduled `pg_dump` + a copy of `/srv/tiles` on the Mac or in Cloudflare R2.

### Layers API
- Topic for posts: **9000+ layers** on the frontend (load limits, how many can be shown at once).
- FastAPI for the layers API (`api/`); Django is a separate admin service (tenants, users, JWT), see plan step 5.
