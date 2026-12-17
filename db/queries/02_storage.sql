-- Where the disk space goes: table, indexes and total size of `features`, then the geometry split into
-- simple (<= 12 points) and complex shapes per layer kind.
-- This is how the 134 MB → 38 MB problem was found: a few complex edge cells held most of the bytes.
-- Sizes include dead rows until the table is vacuumed; after mass deletes run VACUUM FULL ANALYZE features
-- (locks the table) to get the real numbers.

SELECT (SELECT count(*) FROM layers)   AS layers,
       (SELECT count(*) FROM features) AS features,
       pg_size_pretty(pg_relation_size('features'))              AS table_size,
       pg_size_pretty(pg_relation_size('features_geom_gist'))    AS gist_index,
       pg_size_pretty(pg_relation_size('features_layer_id_idx')) AS layer_index,
       pg_size_pretty(pg_total_relation_size('features'))        AS total;

SELECT l.kind,
       CASE WHEN ST_NPoints(f.geom) <= 12 THEN 'simple' ELSE 'complex' END AS shape,
       count(*)                          AS features,
       round(avg(ST_NPoints(f.geom)))    AS avg_points,
       max(ST_NPoints(f.geom))           AS max_points,
       pg_size_pretty(sum(ST_MemSize(f.geom))) AS geom_size
FROM features f
JOIN layers l ON l.id = f.layer_id
GROUP BY 1, 2
ORDER BY 1, 2;
