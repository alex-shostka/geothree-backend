-- A quick look at one layer: its row in `layers`, the first features with attributes and point
-- counts, and one feature as GeoJSON, which is the shape the API will return to the frontend.
--
-- Parameters (-v name=value): slug (default ams-stadsdelen), limit (default 10).

\if :{?slug} \else \set slug ams-stadsdelen \endif
\if :{?limit} \else \set limit 10 \endif

SELECT id, slug, name, kind, source, created_at
FROM layers WHERE slug = :'slug';

SELECT f.id, f.props, ST_GeometryType(f.geom) AS type, ST_NPoints(f.geom) AS points
FROM features f
WHERE f.layer_id = (SELECT id FROM layers WHERE slug = :'slug')
ORDER BY f.id
LIMIT :limit;

SELECT left(ST_AsGeoJSON(f.geom, 6), 300) AS geojson_start
FROM features f
WHERE f.layer_id = (SELECT id FROM layers WHERE slug = :'slug')
ORDER BY f.id
LIMIT 1;
