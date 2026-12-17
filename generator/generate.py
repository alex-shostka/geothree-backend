"""Synthetic layer generator.

Creates many polygon layers over Amsterdam and writes them straight into
layers/features. It exists to test the database, the API and the frontend at
the scale of thousands of layers, which real data cannot provide.

Each layer is a random tessellation (a square grid, a hexagon grid or Voronoi
cells around random points) with a random cell size, clipped to the city
boundary. The boundary is the union of the already loaded ams-stadsdelen layer.
Cells are built in a local metric plane centred on the city: degrees are
converted to metres, with longitude scaled by cos(latitude). That keeps the
cells from being stretched; they are converted back to lon/lat before writing.

The boundary is simplified (25 m by default) before clipping. The detailed
outline has ~10 000 points, and every cell on the edge would inherit its piece
of it: in a first run, edge cells made up 46% of the features but 92% of the
geometry volume (136 points on average instead of 7). Synthetic layers are
meant to model many layers, not to copy the coastline thousands of times.
Rows go into features through COPY, the fastest way to bulk-load PostgreSQL.

Synthetic layers have kind = 'synthetic' and slugs syn-00001, syn-00002, ...
New runs continue the numbering; --reset first deletes every synthetic layer
(their features go with them through ON DELETE CASCADE).

The connection comes from the standard libpq variables (PGHOST, PGUSER, ...).

    python generate.py --layers 9000 --features 100 --seed 1 --reset
"""

import argparse
import json
import math
import time

import numpy as np
import psycopg
import shapely

M_PER_DEG_LAT = 110_574
M_PER_DEG_LON_EQUATOR = 111_320


class LocalPlane:
    def __init__(self, lon0: float, lat0: float):
        self.lon0, self.lat0 = lon0, lat0
        self.kx = M_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))

    def to_local(self, geoms):
        return shapely.transform(geoms, lambda c: np.column_stack(
            ((c[:, 0] - self.lon0) * self.kx, (c[:, 1] - self.lat0) * M_PER_DEG_LAT)))

    def to_lonlat(self, geoms):
        return shapely.transform(geoms, lambda c: np.column_stack(
            (c[:, 0] / self.kx + self.lon0, c[:, 1] / M_PER_DEG_LAT + self.lat0)))


def square_grid(bounds, size, rng):
    minx, miny, maxx, maxy = bounds
    xs = np.arange(minx - rng.uniform(0, size), maxx, size)
    ys = np.arange(miny - rng.uniform(0, size), maxy, size)
    gx, gy = (a.ravel() for a in np.meshgrid(xs, ys))
    return shapely.box(gx, gy, gx + size, gy + size)


def hex_grid(bounds, size, rng):
    # Flat-top hexagons with circumradius r and the same area as a size x size square.
    minx, miny, maxx, maxy = bounds
    r = size * math.sqrt(2 / (3 * math.sqrt(3)))
    w, h = 1.5 * r, math.sqrt(3) * r
    cols = np.arange(minx - rng.uniform(0, w), maxx + w, w)
    rows = np.arange(miny - rng.uniform(0, h), maxy + h, h)
    cx, cy = np.meshgrid(cols, rows)
    cy = cy + (np.arange(len(cols)) % 2) * h / 2
    angles = np.radians(np.arange(0, 420, 60))  # 7 vertices: the ring is closed
    ring = np.column_stack((np.cos(angles), np.sin(angles))) * r
    centers = np.column_stack((cx.ravel(), cy.ravel()))
    return shapely.polygons(centers[:, None, :] + ring[None, :, :])


def voronoi(bounds, size, rng):
    minx, miny, maxx, maxy = bounds
    n = max(3, int((maxx - minx) * (maxy - miny) / size**2))
    points = np.column_stack((rng.uniform(minx, maxx, n), rng.uniform(miny, maxy, n)))
    envelope = shapely.box(*bounds)
    cells = shapely.voronoi_polygons(shapely.multipoints(points), extend_to=envelope)
    return shapely.get_parts(cells)


GENERATORS = {"squares": square_grid, "hexagons": hex_grid, "voronoi": voronoi}


def clip(cells, boundary):
    """Keeps the parts of the cells inside the (prepared) boundary.

    Cells strictly inside are kept as they are; only the ones crossing the
    border go through the expensive intersection. Degenerate results (lines,
    points, empty) are dropped.
    """
    cells = cells[shapely.intersects(boundary, cells)]
    inside = shapely.contains_properly(boundary, cells)
    cells = np.concatenate([cells[inside], shapely.intersection(cells[~inside], boundary)])
    polygonal = np.isin(shapely.get_type_id(cells), (3, 6))  # Polygon, MultiPolygon
    return cells[polygonal & (shapely.area(cells) > 0)]


def load_boundary(conn):
    row = conn.execute("""
        SELECT ST_AsBinary(ST_Union(f.geom))
        FROM features f JOIN layers l ON l.id = f.layer_id
        WHERE l.slug = 'ams-stadsdelen'
    """).fetchone()
    if row[0] is None:
        raise SystemExit("ams-stadsdelen is empty: run db/load/amsterdam_gebieden.sh first")
    return shapely.from_wkb(row[0])


def write_layer(conn, number, kind, size, cells, rng):
    layer_id = conn.execute(
        "INSERT INTO layers (slug, name, kind, source) VALUES (%s, %s, 'synthetic', %s) RETURNING id",
        (f"syn-{number:05d}", f"Synthetic {number}: {kind}, ~{size:.0f} m", "generator/generate.py"),
    ).fetchone()[0]
    wkb = shapely.to_wkb(shapely.set_srid(cells, 4326), hex=True, include_srid=True)
    values = rng.uniform(0, 100, len(cells)).round(2)
    classes = rng.choice(list("abcde"), len(cells))
    with conn.cursor() as cur, cur.copy("COPY features (layer_id, props, geom) FROM STDIN") as copy:
        for i, (geom, value, cls) in enumerate(zip(wkb, values, classes)):
            copy.write_row((layer_id, json.dumps({"i": i, "value": float(value), "class": str(cls)}), geom))


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic polygon layers over Amsterdam.")
    parser.add_argument("--layers", type=int, default=100, help="number of layers to add (default 100)")
    parser.add_argument("--features", type=int, default=100, help="average features per layer (default 100)")
    parser.add_argument("--seed", type=int, help="random seed, for a repeatable result")
    parser.add_argument("--reset", action="store_true", help="delete all synthetic layers first")
    parser.add_argument("--boundary-tolerance", type=float, default=25,
                        help="simplify the city boundary by this many metres before clipping (default 25, 0 = off)")
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)

    with psycopg.connect() as conn:
        if args.reset:
            deleted = conn.execute("DELETE FROM layers WHERE kind = 'synthetic'").rowcount
            conn.commit()
            print(f"deleted {deleted} synthetic layers")

        city = load_boundary(conn)
        plane = LocalPlane(city.centroid.x, city.centroid.y)
        boundary = plane.to_local(city)
        detailed_points = shapely.get_num_coordinates(boundary)
        if args.boundary_tolerance > 0:
            boundary = shapely.simplify(boundary, args.boundary_tolerance, preserve_topology=True)
        print(f"city boundary: {detailed_points} -> {shapely.get_num_coordinates(boundary)} points")
        shapely.prepare(boundary)

        start = conn.execute(
            "SELECT coalesce(max(substr(slug, 5)::int), 0) FROM layers WHERE slug LIKE 'syn-%'"
        ).fetchone()[0]

        started, total = time.perf_counter(), 0
        for number in range(start + 1, start + args.layers + 1):
            kind = str(rng.choice(list(GENERATORS)))
            # Cell size such that, on average, `features` cells cover the city.
            size = math.sqrt(boundary.area / (args.features * rng.uniform(0.25, 1.75)))
            cells = clip(GENERATORS[kind](boundary.bounds, size, rng), boundary)
            write_layer(conn, number, kind, size, plane.to_lonlat(cells), rng)
            conn.commit()
            total += len(cells)
            done = number - start
            if done % 100 == 0 or done == args.layers:
                elapsed = time.perf_counter() - started
                print(f"{done}/{args.layers} layers, {total} features, {elapsed:.1f} s")


if __name__ == "__main__":
    main()
