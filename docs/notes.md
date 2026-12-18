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

### Services (`docker-compose.yml`)
| Service | Image / build | Purpose |
|---|---|---|
| `db` | `postgis/postgis:17-3.5` (PostgreSQL 17, PostGIS 3.5.2, GEOS 3.9, PROJ 7.2) | Layers and features |
| `portainer` | `portainer/portainer-ce:lts` | Docker GUI, port `9443` |
| `tiles` | `./tiles` | FastAPI raster tile server, port `8000` |
| `generator` | `./generator`, profile `tools` | Synthetic layer generator, run on demand |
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
- The `postgis_tiger_geocoder` extension (a US geocoder that ships with the image) was dropped by hand.
- Migrations: `0001_initial_schema` is the baseline that replaced the hand-applied `db/schema.sql`.
  Checked on an empty test database (`upgrade` → `downgrade base` → `upgrade`), then compared with the
  live schema via `pg_dump -s`. The only difference was `ALTER TABLE features CLUSTER ON features_geom_gist`,
  left by the CLUSTER experiment: schema drift that happened outside migrations. It is kept out of the
  migrations on purpose (physical order is an operational choice, decided with the API).
  The live database was attached with `alembic stamp 0001`.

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
  (~6500 features/s) on the VM.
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
Python, FastAPI, Uvicorn, Shapely, NumPy, psycopg 3, Docker, Docker Compose (profiles), PostgreSQL 17,
PostGIS 3.5, GDAL/OGR (`ogr2ogr`, WFS driver), OGC WFS, coordinate reference systems (RD New → WGS84),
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
- `.env` variables are not visible in `docker compose exec db psql -U "$POSTGRES_USER"` → they exist only
  inside the container: `docker compose exec db sh -c 'psql -U "$POSTGRES_USER" ...'`.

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
  tunnel; bind them to `127.0.0.1` in compose, because Docker bypasses ufw.
- Check **arm64 images**: `postgis/postgis` (historically amd64 only; fallbacks are `imresamu/postgis` or a
  custom build `FROM postgres:17` + `postgresql-17-postgis-3`, which also gets a newer GEOS), GeoServer.
  The Python services, Portainer and Martin are fine.
- Apply the Docker exclusion for systemd-networkd right away (see "Solved problems").
- Migration: `git clone` → create `.env` by hand → `rsync` tiles to `/srv/tiles` → `docker compose up -d`
  → `docker compose run --rm --build migrate upgrade head` → `db/load/amsterdam_gebieden.sh`.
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
- FastAPI for the layers API; Django is a separate admin service (tenants, users, JWT), see plan step 5.
