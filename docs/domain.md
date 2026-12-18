# Subject area: map layers of Amsterdam

This document describes the subject area of the project in plain words, the way a database textbook
describes its demo database before showing any SQL. It says which things exist in the domain, how they
relate and which rules hold. Data types, keys and constraints live in the schema (the Alembic
migrations in `migrate/alembic/versions/`); this text explains *why* the schema looks the way it does.

Every entity is marked: **[built]** exists in the database now, **[planned]** comes with a step of
[plan.md](plan.md). The real situation is simplified on purpose, but the essential parts are kept.

## The idea

A web service shows a 3D scene of Amsterdam (the GEO Three Scene frontend). On top of the base map the
user switches on **thematic layers**: city districts, buildings, trees, parking spaces, sensors. There can
be very many layers: thousands, up to 9000 and more. Some come from real open data of the city, others
are generated to test the system at that scale. Organisations (tenants) keep their own layers, and their
users see only what they are allowed to see. Some objects are alive: sensors send readings every few
seconds, and the map shows the latest values.

## Base map [built, outside the database]

Under all layers lies a raster **base map**. It is cut into square 256×256 PNG pictures, **tiles**, in the
common XYZ scheme: at zoom level `z` the world is a grid of `2^z × 2^z` tiles, numbered by column `x` and
row `y`. The tiles are files on disk, not rows in the database: a tile is never queried by its content,
only fetched by its address, and a file system does that best. A tile that does not exist is answered
with an empty transparent picture, so the map has no holes or errors at the edge of the covered area.

## Coordinates and coordinate reference systems

Every object on the map has a place on the Earth, given by coordinates. Coordinates mean nothing without
a **coordinate reference system** (CRS), identified by an EPSG code:

- **EPSG:4326 (WGS84)**: longitude and latitude in degrees, the system of GPS. All geometry in our
  database is stored in it, so any two layers can be compared directly.
- **EPSG:28992 (RD New, Amersfoort)**: the Dutch national system, in metres. Amsterdam publishes its data
  in it, so every real layer is reprojected to 4326 on import.
- **EPSG:3857 (Web Mercator)**: the projection of web maps and tiles.

Degrees are not metres: one degree of longitude in Amsterdam is about 68 km, one degree of latitude
about 111 km. Areas and distances are therefore computed either in a metric system (28992) or on the
`geography` type, never in raw degrees. The list of known systems is PostGIS's own `spatial_ref_sys` table.

## Geometry

The shape of an object is its **geometry**, following the OGC Simple Features standard (ISO 19125):

- **Point**: a tree, a sensor, a lamp post;
- **LineString**: a street, a canal axis, a cable;
- **Polygon**: a district, a building footprint, a parking space; may have holes (a courtyard);
- **Multi\*** variants for objects made of several parts (a district split by water);
- curved geometries (arcs) exist in the Amsterdam source data, but are turned into straight segments on
  import, because most tools handle only straight lines.

A geometry must be **valid**: a polygon must not cross itself, holes must lie inside it. Invalid geometry
gives wrong answers in spatial operations, so it is checked on import.

## Layers [built]

A **layer** is a named collection of objects of one theme: "Amsterdam neighbourhoods", "Trees",
"Synthetic layer 00042". In GIS terms a layer is a *feature type* or *feature class*. Each layer has:

- a **slug**: a short unique machine name of lowercase Latin letters, digits, `-` and `_`
  (`ams-buurten`, `syn-00042`). It appears in URLs, so it is restricted to safe characters;
- a human-readable **name**;
- a **kind**: `real` (from an external source) or `synthetic` (made by our generator);
- a **source**: where the data came from (a URL of a web service, or empty for synthetic layers);
- the time it was created.

The layer catalogue is a typical part of any geodatabase. Besides the fields above, real catalogues
(ISO 19115 metadata) also keep the spatial **extent** (bounding box), the number of objects, the licence,
the date of the last update and the geometry type. We will add what the API actually needs: the extent
and the count are wanted by `GET /v1/layers/{slug}` (step 2).

Thousands of layers are **not** thousands of tables. All layers share one table of objects, and a layer is
one row in the catalogue. Adding a layer is an `INSERT`, not a schema change.

## Features [built]

A **feature** is one object of the real world on the map: one neighbourhood, one tree, one building. In
the original OGC wording, "the feature is the quantum of geographic information". Every feature belongs
to exactly one layer and has:

- a **geometry** (see above), always in EPSG:4326;
- **attributes** (properties): name, code, construction year, tree species, and so on. Different layers
  have entirely different attributes, so they are stored as a free-form JSON document (`props`) instead of
  columns. The price: the database does not check their types, and the meaning of each attribute is known
  only from the layer's source.

When a layer is deleted, its features are deleted with it. When a real layer is refreshed from its
source, its features are replaced as a whole in one transaction: a reader sees either the old version or
the new one, never a half-loaded layer.

The main question asked of features is spatial: **"what is inside this rectangle on the screen?"** (a
bounding box, bbox). It is answered with a spatial index (GiST, an R-tree), which finds candidates by
their bounding boxes without looking at every row. The second most common question is "all objects of
layer N", answered by an ordinary B-tree index on the layer.

## Territorial division of Amsterdam [built, as layers]

The real layers come from the city's register of areas (*gebieden*), published as an OGC WFS service.
The city is divided into nested areas:

| Level | Dutch | Count | Code example |
|---|---|---|---|
| City district | stadsdeel | 9 | `A` (Centrum) |
| Area (for the city's area plans) | gebied (GGW-gebied) | 25 | |
| Quarter | wijk | 110 | `AD` |
| Neighbourhood | buurt | 518 | `AD05` |
| Building block | bouwblok | thousands | not loaded yet |

Rules that hold in the data and that we rely on:

- the levels nest: every neighbourhood lies in one quarter, every quarter in one city district;
- the **codes nest as well**: neighbourhood `AD05` belongs to quarter `AD`, which belongs to city district
  `A`, so the parent is found by the code prefix, without any geometry;
- the areas of one level cover the city without gaps and overlaps: neighbours only touch;
- districts, quarters and neighbourhoods each cover 243.7 km²; GGW areas cover less (214.7 km²),
  because they leave out Westpoort, the port;
- every area has a period of validity in the register: borders change from time to time.

Each level is stored as a separate layer (`ams-stadsdelen`, `ams-wijken`, ...), with the register's
attributes in `props`. The hierarchy is not stored as foreign keys: it follows from the codes and from
the geometry ("which neighbourhood contains this point" is a typical spatial join).

Other real datasets of the same city portal that fit the scene: trees (*bomen*, points with species and
height), buildings (*BAG panden*, footprints with construction year), parking spaces (*parkeervakken*,
polygons with type and number of places).

## Synthetic layers [built]

Real data has a few dozen layers at most, but the system must be tested at thousands. **Synthetic
layers** fill that gap: each is a random tessellation of the city (a grid of squares, of hexagons, or
Voronoi cells) with a random cell size, clipped to the city boundary. Their slugs are `syn-00001`,
`syn-00002`, ...; their kind is `synthetic`. They can all be deleted at once without touching real data.
Currently there are 1000 of them, ~139 000 features in total.

## Tenants, users and permissions [planned, step 5]

The service is used by several **organisations** (tenants): for example the city's green department and a
parking company. Each tenant has its own **users**. A user may belong to more than one tenant and has a
**role** in each: viewer, editor or admin.

Every layer has an **owner tenant**, except public layers, which everybody sees (the city's open data).
A tenant may **grant** access to its layer to another tenant, for reading or for editing. The rule "a user
sees only the features of layers they may read" is enforced by the database itself (row-level security),
not only by the API, so a bug in one endpoint cannot leak another tenant's data.

Because users are people in the EU, personal data falls under the GDPR: a user can export everything
stored about them and ask for it to be deleted.

## API keys [planned, step 6]

Programs, not people, also call the API. A tenant issues **API keys** to them; each key has a limit of
requests per minute, and requests over the limit are refused.

## Jobs and exports [planned, step 7]

Heavy operations are not done inside an HTTP request but as **jobs**: importing a large file into a new
layer, exporting a layer to GeoJSON or CSV, recalculating a layer's statistics. A job is created by a user,
waits in a queue, is picked up by a worker and ends in one of the states:

- `queued` (waiting in the queue);
- `running` (a worker is busy with it);
- `done` (finished; an export has a result file);
- `failed` (finished with an error, which is recorded).

The result file of an export is kept in object storage (S3), and the user gets a temporary download link.

## Sensors and readings [planned, step 8]

Some objects on the map are **sensors** placed around the city: air quality, noise, water level, a
counter of passing bicycles. A sensor has a fixed location (a point), a type and the **quantities** it
measures, each in its own unit (µg/m³, dB, cm). The model is a simplified version of the OGC
SensorThings standard (Thing, Location, Datastream, Observation).

A sensor sends **readings**: a time, a quantity and a value. Readings arrive often (every few seconds from
every sensor), are never changed after arrival and are almost always asked for by time range ("the last
hour", "daily averages for the last month"). That is a **time series**, stored in a table built for it
(a TimescaleDB hypertable), with pre-computed averages per minute, hour and day. The frontend receives
new readings live, without polling.

A sensor may break or be moved. A new location is a new period, not an overwritten coordinate, so old
readings stay tied to the place where they were taken.

## Diagram

```mermaid
erDiagram
    LAYER ||--o{ FEATURE : contains
    TENANT |o--o{ LAYER : owns
    TENANT ||--o{ LAYER_GRANT : "gives access"
    LAYER ||--o{ LAYER_GRANT : "shared through"
    TENANT ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : "belongs via"
    TENANT ||--o{ API_KEY : issues
    USER ||--o{ JOB : starts
    LAYER |o--o{ JOB : "subject of"
    SENSOR ||--o{ READING : sends
    QUANTITY ||--o{ READING : "measured as"

    LAYER {
        int id PK
        text slug UK
        text name
        text kind "real | synthetic"
        text source
        timestamptz created_at
    }
    FEATURE {
        bigint id PK
        int layer_id FK
        jsonb props
        geometry geom "EPSG:4326"
    }
    TENANT {
        int id PK
        text name
    }
    USER {
        int id PK
        text email
    }
    MEMBERSHIP {
        text role "viewer | editor | admin"
    }
    LAYER_GRANT {
        text access "read | edit"
    }
    API_KEY {
        int rate_limit
    }
    JOB {
        text type "import | export | stats"
        text status "queued | running | done | failed"
    }
    SENSOR {
        geometry location "Point"
    }
    QUANTITY {
        text unit
    }
    READING {
        timestamptz time
        float value
    }
```

Only `LAYER` and `FEATURE` exist today; the attributes of planned entities are fixed when their step
starts.

## Questions the database must answer

Like the textbook's demo database, this one is meant for practising SQL. Typical questions, from simple
to harder:

1. Which layers exist, how many features does each have, what kind are they?
2. Which features of any layer fall into this rectangle on the screen? (bbox, GiST index)
3. In which neighbourhood is this point? (point-in-polygon)
4. Which neighbourhoods does quarter `AD` consist of: by code prefix, and by geometry? Do both agree?
5. Which neighbourhoods border this one? (`ST_Touches`)
6. What is the area of each city district in km²? (reprojection to a metric system)
7. How many trees grow in each neighbourhood, per 1000 m²? (spatial join and aggregation)
8. Which layers may user U see, and how many of their features are in the bbox? (permissions)
9. What was the average value of each sensor per hour for the last day? (time series)
10. Which sensors lie within 500 m of this building? (distance on `geography`)

## Open design questions

Decided later, when the API shows which access pattern matters most:

- store each layer's extent, feature count and geometry type in the catalogue, or compute them on
  request;
- describe the attributes of a layer with a schema (which keys `props` has and their types), or keep
  them fully free;
- keep the history of real layers (borders change) or only the current version;
- the physical order of `features` on disk: by space (`CLUSTER` on GiST) or by layer; see the
  measurements in [notes.md](notes.md#cache-and-physical-order-1004-layers-139-307-features-38-mb-table-03_bbox_explain).

## Sources

Standards and models:
- [Simple Features (OGC / ISO 19125), overview](https://en.wikipedia.org/wiki/Simple_Features)
- [OGC Abstract Specification 99-105r2: features, feature types, attribute domains](https://docs.ogc.org/as/99-105r2/99-105r2.pdf)
- [OGC Abstract Specification Topic 5: Features and geometry](https://docs.ogc.org/as/17-087r13/17-087r13.html)
- [OGC Abstract Specification Topic 23: GeoPackage conceptual and logical model](https://docs.ogc.org/as/21-053r1/21-053r1.html)
- [GDAL vector data model: datasets, layers, features](https://gdal.org/en/stable/user/vector_data_model.html)

Teaching example of a spatial database:
- [Introduction to PostGIS workshop (New York City sample data)](https://postgis.net/workshops/en/postgis-intro/schemas.html)

Amsterdam open data:
- [Gebieden WFS (city districts, quarters, neighbourhoods)](https://api.data.amsterdam.nl/v1/wfs/gebieden/)
- [Bomen (trees)](https://api.data.amsterdam.nl/v1/docs/datasets/bomen.html)
- [BAG (buildings and addresses)](https://api.data.amsterdam.nl/v1/docs/datasets/bag.html)
- [Parkeervakken (parking spaces)](https://api.data.amsterdam.nl/v1/docs/datasets/parkeervakken.html)
