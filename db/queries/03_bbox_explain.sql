-- The query the layers API will run most: "what is inside this screen rectangle".
-- Three plans for the same bbox, compared with EXPLAIN (ANALYZE, BUFFERS):
--   A. all layers, GIST index on geom (expected: Bitmap Index Scan on features_geom_gist);
--   B. one layer (expected: the layer_id B-tree, since a layer has only ~140 rows);
--   C. query A with index scans forbidden: a full table scan, the baseline the index saves us from.
-- In the output compare "actual time", "rows" and "Buffers: shared hit/read" (8 KB pages touched).
-- C switches the planner settings with SET LOCAL inside a transaction, so they don't leak.
--
-- Parameters (-v name=value): xmin ymin xmax ymax (WGS84, default ≈ screen around Centrum), slug.

\if :{?xmin} \else \set xmin 4.880 \endif
\if :{?ymin} \else \set ymin 52.365 \endif
\if :{?xmax} \else \set xmax 4.905 \endif
\if :{?ymax} \else \set ymax 52.380 \endif
\if :{?slug} \else \set slug syn-00500 \endif

\echo '--- A. all layers, GIST'
EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*) FROM features
WHERE geom && ST_MakeEnvelope(:xmin, :ymin, :xmax, :ymax, 4326);

\echo '--- B. one layer'
EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*) FROM features
WHERE layer_id = (SELECT id FROM layers WHERE slug = :'slug')
  AND geom && ST_MakeEnvelope(:xmin, :ymin, :xmax, :ymax, 4326);

\echo '--- C. all layers, no index'
BEGIN;
SET LOCAL enable_indexscan = off;
SET LOCAL enable_bitmapscan = off;
EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*) FROM features
WHERE geom && ST_MakeEnvelope(:xmin, :ymin, :xmax, :ymax, 4326);
ROLLBACK;
