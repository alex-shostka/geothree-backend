-- What is in the database: layers by kind, feature counts, invalid geometries,
-- and per-layer details for the real (non-synthetic) layers.
-- First thing to run after a load or a generator run.

SELECT l.kind,
       count(DISTINCT l.id) AS layers,
       count(f.id)          AS features,
       count(*) FILTER (WHERE NOT ST_IsValid(f.geom)) AS invalid
FROM layers l
LEFT JOIN features f ON f.layer_id = l.id
GROUP BY l.kind;

-- Real layers: size and total area. Each Amsterdam level should cover ~243.7 km²
-- (ggwgebieden less: it leaves out Westpoort).
SELECT l.slug,
       count(*)                AS features,
       sum(ST_NPoints(f.geom)) AS points,
       round((sum(ST_Area(f.geom::geography)) / 1e6)::numeric, 1) AS area_km2
FROM layers l
JOIN features f ON f.layer_id = l.id
WHERE l.kind = 'real'
GROUP BY l.slug
ORDER BY features;
