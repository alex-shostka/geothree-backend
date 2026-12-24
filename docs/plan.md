# geothree-backend — plan

**Scope:** every item of the **Fullstack** square of the competency map, trained on this one demo project as
deeply as it allows. The Software Engineer (Geospatial) square is out of scope: no vector tiles, Martin,
GeoServer or geometry research beyond what the API needs. Java, C#, Go, PHP and C++ are also put off: the
owner will study them separately later, so their tasks are listed under "Later" and the services that
would have used them are written in Python. The competency map itself is **not updated yet**.

Details, measurements and lessons go to [notes.md](notes.md); this file says what is done, what is next
and which map item each task trains.

Status: ✅ done · ▶ next · ☐ to do · ⏸ later (studied separately).
Depth follows the map's priority: **deep** for ★ База, **working** for ✦ Нужно знать,
**minimal** for "Плюс к профилю" (enough to have touched it and to talk about it).

## Coverage of the Fullstack square

| Map item                                               | Priority | Depth   | How the project uses it                                                          | Steps         |
| ------------------------------------------------------ | -------- | ------- | -------------------------------------------------------------------------------- | ------------- |
| Python                                                 | ★        | deep    | Generator, layers API, tests, workers, simulator                                 | 1, 2, 6, 7, 8 |
| REST API: проектирование                               | ★        | deep    | Layers API: resources, pagination, filters, errors, versioning, auth             | 2, 5          |
| SQL: PostgreSQL / MySQL (+ psycopg)                    | ★        | deep    | Schema, indexes, EXPLAIN, RLS, migrations, TimescaleDB                           | 1, 2, 5, 8    |
| Docker                                                 | ★        | deep    | Compose, multi-stage arm64 builds, healthchecks, offline bundle                  | all           |
| FastAPI                                                | ✦        | working | Main layers API                                                                  | 2             |
| Java / Spring Boot / Hibernate (+ Maven)               | ✦        | ⏸       | Later: layer statistics service (JPA + Hibernate Spatial)                        | —             |
| Node.js                                                | ✦        | working | Realtime gateway: WebSocket + GraphQL BFF                                        | 8             |
| Multi-tenant, права доступа (+ GDPR, EU hosting)       | ✦        | working | Tenants, users, JWT, per-layer permissions, RLS, data export/delete              | 5             |
| Git                                                    | ✦        | working | Branches, PRs, tags and releases, changelog                                      | 4             |
| CI/CD (+ GitLab CI, ArgoCD, feature flags, rollback)   | ✦        | working | GitHub Actions: tests, arm64 builds, deploy; ArgoCD in step 10                   | 4, 10         |
| AWS / Azure (+ Lambda, API Gateway, Step Functions)    | ✦        | working | Nightly WFS sync as a serverless pipeline in the AWS free tier                   | 11            |
| AI-инструменты разработки (+ MCP)                      | ✦        | working | Claude Code with CLAUDE.md throughout; a Postgres MCP server; interview examples | all, 12       |
| Публичные API, SDK, документация                       | +        | minimal | OpenAPI docs, generated TypeScript SDK, API keys, rate limits                    | 2, 6          |
| Django (+ GeoDjango)                                   | +        | minimal | Admin service: tenants, users and the layer catalogue, issues JWTs               | 5             |
| GraphQL                                                | +        | minimal | GraphQL BFF in the Node.js gateway                                               | 8             |
| C# / .NET (+ ASP.NET Core)                             | +        | ⏸       | Later: export service rewritten in ASP.NET Core                                  | —             |
| PHP                                                    | +        | ⏸       | Later: one read-only endpoint                                                    | —             |
| Go / Rust                                              | +        | ⏸       | Later: sensor simulator rewritten in Go                                          | —             |
| C++                                                    | +        | ⏸       | Later: one geometry routine compiled to WASM                                     | —             |
| Redis                                                  | +        | minimal | API response cache, rate limiting, pub/sub                                       | 6             |
| TimescaleDB / InfluxDB                                 | +        | minimal | Sensor telemetry in a hypertable                                                 | 8             |
| Распределённые системы: event-driven, Kafka / RabbitMQ | +        | minimal | RabbitMQ job queue, Kafka telemetry stream                                       | 7, 8          |
| S3 / object storage                                    | +        | minimal | MinIO for exports, Cloudflare R2 for backups                                     | 7, 9          |
| Observability: Sentry, Grafana, OTel                   | +        | minimal | OpenTelemetry in every service, Grafana stack, Sentry                            | 9             |
| Kubernetes                                             | +        | minimal | Move the stack to single-node k3s                                                | 10            |
| Terraform (+ Ansible)                                  | +        | minimal | Oracle VM and network in Terraform, host setup in Ansible                        | 3             |
| On-prem / edge / закрытые контуры                      | +        | minimal | Offline install: image bundle and a local registry, no internet                  | 3             |

Memory: 12 GB on Oracle is not enough for everything at once. Core services run all the time; Kafka and
Grafana run under compose profiles when needed. Running them on schedule also counts as
real load against idle reclamation.

## Step 1 — Data in PostGIS

| #   | Task                                                                                     | Map items           | Status |
| --- | ---------------------------------------------------------------------------------------- | ------------------- | ------ |
| 1.1 | Schema: `layers` + `features`, GIST and B-tree indexes, `staging` schema                 | SQL                 | ✅     |
| 1.2 | Amsterdam districts from the city WFS into `features`                                    | SQL, Docker         | ✅     |
| 1.3 | Synthetic layer generator (Shapely, NumPy, psycopg `COPY`), compose profile `tools`      | Python, SQL, Docker | ✅     |
| 1.4 | 1000 synthetic layers, `EXPLAIN (ANALYZE, BUFFERS)`: GIST vs full scan                   | SQL                 | ✅     |
| 1.5 | pgAdmin in compose                                                                       | Docker              | ✅     |
| 1.6 | Table size analysis: 134 → 38 MB                                                         | SQL                 | ✅     |
| 1.7 | Save the useful queries to `db/queries/`                                                 | SQL                 | ✅     |
| 1.8 | Schema migrations instead of a hand-applied `schema.sql` (Alembic, plain SQL)            | SQL, Python         | ✅     |
| 1.9 | Native PostgreSQL 18 on the host: cluster, roles, `pg_hba.conf`, access from containers  | SQL, Docker         | ✅     |

## Step 2 — Layers API (FastAPI)

| #   | Task                                                                                         | Map items               | Status |
| --- | -------------------------------------------------------------------------------------------- | ----------------------- | ------ |
| 2.1 | `api` service in compose, settings from env, connection pool                                 | Python, FastAPI, Docker | ☐      |
| 2.2 | `GET /v1/layers`: pagination (cursor vs offset), filters, sorting                            | REST, SQL               | ☐      |
| 2.3 | `GET /v1/layers/{slug}`: metadata, bbox, feature count                                       | REST                    | ☐      |
| 2.4 | `GET /v1/layers/{slug}/features?bbox=&zoom=`: GeoJSON, simplification per zoom, result limit | REST, SQL               | ☐      |
| 2.5 | Write operations: create/update/delete a layer, upload GeoJSON                               | REST                    | ☐      |
| 2.6 | Pydantic models, consistent errors (RFC 9457), ETag / caching headers                        | FastAPI, REST           | ☐      |
| 2.7 | OpenAPI docs and a generated TypeScript SDK for the frontend                                 | Публичные API, SDK      | ☐      |
| 2.8 | pytest against a throwaway test database                                                     | Python                  | ☐      |
| 2.9 | Load test with 9000 layers (k6 or locust)                                                    | REST, SQL               | ☐      |

## Step 3 — Infrastructure as code and the move to Oracle

Oracle checklist in [notes.md](notes.md#move-to-oracle-cloud-always-free).

| #   | Task                                                                               | Map items             | Status |
| --- | ---------------------------------------------------------------------------------- | --------------------- | ------ |
| 3.1 | `.env.example`, ports 5050/9443 bound to `127.0.0.1`, healthchecks, pinned deps    | Docker                | ☐      |
| 3.2 | Multi-stage arm64 images with `docker buildx`                                      | Docker                | ☐      |
| 3.3 | Oracle VM, network and security rules in Terraform (OCI provider)                  | Terraform             | ☐      |
| 3.4 | Host setup in Ansible: Docker, PostgreSQL cluster and roles, networkd fix, firewall | Terraform (+ Ansible) | ☐      |
| 3.5 | Migration, idle reclamation guard                                                  | Docker                | ☐      |
| 3.6 | Offline install on the local VM: `docker save` bundle, local registry, no internet | On-prem               | ☐      |

## Step 4 — HTTPS, Git workflow and CI/CD

| #   | Task                                                                                      | Map items | Status |
| --- | ----------------------------------------------------------------------------------------- | --------- | ------ |
| 4.1 | Caddy in front of the services, automatic HTTPS, free DNS (DuckDNS)                       | Docker    | ☐      |
| 4.2 | Git workflow: branches, PRs, tags, releases, changelog                                    | Git       | ☐      |
| 4.3 | GitHub Actions: lint and tests on PRs                                                     | CI/CD     | ☐      |
| 4.4 | GitHub Actions: arm64 image builds to GHCR, deploy over SSH, rollback to the previous tag | CI/CD     | ☐      |
| 4.5 | Feature flags for new API behaviour                                                       | CI/CD     | ☐      |

## Step 5 — Tenants, users and permissions

| #   | Task                                                                            | Map items          | Status |
| --- | ------------------------------------------------------------------------------- | ------------------ | ------ |
| 5.1 | Django admin service: tenants, users, layer catalogue on GeoDjango models       | Django             | ☐      |
| 5.2 | JWT issued by Django, checked by FastAPI                                        | Multi-tenant, REST | ☐      |
| 5.3 | Per-layer permissions, row-level security in PostgreSQL                         | Multi-tenant, SQL  | ☐      |
| 5.4 | GDPR basics: per-user data export and delete, encryption in transit and at rest | Multi-tenant       | ☐      |

## Step 6 — Redis

| #   | Task                                                               | Map items            | Status |
| --- | ------------------------------------------------------------------ | -------------------- | ------ |
| 6.1 | Cache for layer list and features responses, invalidation on write | Redis, Python        | ☐      |
| 6.2 | API keys and rate limiting                                         | Redis, Публичные API | ☐      |

## Step 7 — Event-driven jobs

| #   | Task                                                                     | Map items                      | Status |
| --- | ------------------------------------------------------------------------ | ------------------------------ | ------ |
| 7.1 | RabbitMQ: "layer changed" events and import/export jobs                  | Распределённые системы         | ☐      |
| 7.2 | Python worker: consumes jobs, recomputes layer statistics                | Python, Распределённые системы | ☐      |
| 7.3 | Export job: layer → GeoJSON/CSV file in MinIO (S3), signed download link | Python, S3                     | ☐      |

## Step 8 — Live data

| #   | Task                                                                   | Map items                      | Status |
| --- | ---------------------------------------------------------------------- | ------------------------------ | ------ |
| 8.1 | Python sensor simulator: points around Amsterdam, telemetry into Kafka | Python, Распределённые системы | ☐      |
| 8.2 | TimescaleDB: telemetry hypertable, continuous aggregates               | TimescaleDB, SQL               | ☐      |
| 8.3 | Node.js gateway: WebSocket push of live readings to the frontend       | Node.js                        | ☐      |
| 8.4 | GraphQL BFF in the same gateway: layers + latest readings in one query | GraphQL, Node.js               | ☐      |

## Step 9 — Observability and backups

| #   | Task                                                                        | Map items     | Status |
| --- | --------------------------------------------------------------------------- | ------------- | ------ |
| 9.1 | OpenTelemetry traces and metrics in the Python and Node.js services         | Observability | ☐      |
| 9.2 | Grafana + Prometheus + Loki (or Grafana Cloud free tier), Sentry for errors | Observability | ☐      |
| 9.3 | Scheduled `pg_dump` and `/srv/tiles` copy to Cloudflare R2, restore drill   | S3, SQL       | ☐      |

## Step 10 — Kubernetes

| #    | Task                                                                      | Map items         | Status |
| ---- | ------------------------------------------------------------------------- | ----------------- | ------ |
| 10.1 | Single-node k3s on the Oracle VM, manifests or Helm for the core services | Kubernetes        | ☐      |
| 10.2 | ArgoCD (GitOps), rolling update and rollback                              | Kubernetes, CI/CD | ☐      |

## Step 11 — Serverless in AWS

| #    | Task                                                                              | Map items   | Status |
| ---- | --------------------------------------------------------------------------------- | ----------- | ------ |
| 11.1 | Lambda + EventBridge: nightly sync of the Amsterdam WFS to S3, budget alerts      | AWS / Azure | ☐      |
| 11.2 | Step Functions pipeline (fetch → validate → notify the API), API Gateway in front | AWS / Azure | ☐      |

## Step 12 — AI tools

| #    | Task                                                                               | Map items      | Status |
| ---- | ---------------------------------------------------------------------------------- | -------------- | ------ |
| 12.1 | Postgres MCP server for Claude Code; write up 1–2 AI-assisted tasks for interviews | AI-инструменты | ☐      |

## Later

Other languages, each studied on its own and then plugged into this project:

- Java / Spring Boot / Hibernate + Maven: layer statistics service, RabbitMQ consumer.
- C# / ASP.NET Core: export service to S3.
- Go: sensor simulator.
- PHP: one read-only endpoint over the layers API.
- C++: one geometry routine compiled to WASM and compared with Shapely.

Other ideas:

- AI demo: incoming emergency messages → a labelled point on the map.
