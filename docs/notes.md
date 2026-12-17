# geothree-backend — project notes

A learning backend for the **GEO Three Scene** frontend (the scene is centred on Amsterdam). The goal is to
go through the fullstack path myself (write it, deploy it, run it) and cover as many technologies from the
competency map as possible. Hosting must be free.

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

### Layer database (`db/schema.sql`)
- `layers`: one row per layer (`slug`, `name`, `kind` = `real` / `synthetic`, `source`).
- `features`: the objects of all layers in one table: `layer_id`, `props jsonb`, `geom geometry(Geometry, 4326)`.
- Indexes: GIST on `geom`, B-tree on `layer_id`. The `staging` schema holds raw imports.
- The `postgis_tiger_geocoder` extension (a US geocoder that ships with the image) was dropped by hand.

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

### Now: step 1 of the map (data in PostGIS)
- Run the generator for 9000 layers; `EXPLAIN ANALYZE` bbox queries with and without the index.
- Simplification per zoom level: `ST_Simplify` opens gaps between neighbouring districts;
  `ST_CoverageSimplify` fixes that but needs GEOS 3.12+, and the current image has GEOS 3.9.
- Keep the useful queries in the repository (material for the post "From table to tile").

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
  → `db/schema.sql` → `db/load/amsterdam_gebieden.sh`.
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

### Layers API (step 2 of the map)
- Topic for posts: **9000+ layers** on the frontend (load limits, how many can be shown at once).
- FastAPI: `/v1/layers` with pagination, bbox filter, GeoJSON, Pydantic schemas, OpenAPI.
- Staying on FastAPI; GeoDjango maybe later as a separate small app.

### Map server
- **Martin**: vector tiles (MVT) straight from PostGIS, lightweight, available for Arm. The main option.
  First write an own `ST_AsMVT` endpoint to understand how it works.
- **GeoServer**: heavier (2–3 GB RAM), but WMS/WFS/OGC appear in many job ads. Run it when needed.
- Memory budget on 12 GB: PostGIS 3–4, FastAPI 1, Martin + Portainer + Caddy ~1, GeoServer 2–3.

### Later
- Authentication and per-layer permissions (JWT, row-level security).
- pytest + GitHub Actions (arm64 image builds, deploy over SSH).
- Live data: MQTT → WebSocket (in Node.js), Redis.
- AI demo: incoming emergency messages → AI understands them → a labelled point on the map.
- Monitoring (Prometheus + Grafana or Uptime Kuma), load tests (k6 / locust).
