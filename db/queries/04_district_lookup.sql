-- Spatial relations on the real Amsterdam layers.
--   1. Point in polygon: which district contains a point, on every level at once
--      (stadsdeel → ggw-gebied → wijk → buurt). Codes nest by prefix: A → AD → AD05.
--      This is what a click on the map will call.
--   2. Neighbours of a district: ST_Touches must be true and the overlap zero. If a load or
--      a simplification breaks the shared borders, the overlap stops being 0 here.
--
-- Parameters (-v name=value): lon lat (default: Dam square), district (naam), layer (slug).

\if :{?lon} \else \set lon 4.8926 \endif
\if :{?lat} \else \set lat 52.3731 \endif
\if :{?district} \else \set district Centrum \endif
\if :{?layer} \else \set layer ams-stadsdelen \endif

SELECT l.slug, f.props->>'naam' AS naam, f.props->>'code' AS code
FROM features f
JOIN layers l ON l.id = f.layer_id
WHERE l.kind = 'real'
  AND ST_Contains(f.geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
ORDER BY l.id;

SELECT n.props->>'naam' AS neighbour,
       ST_Touches(c.geom, n.geom) AS touches,
       round(ST_Area(ST_Intersection(c.geom, n.geom)::geography)::numeric, 1) AS overlap_m2
FROM features c
JOIN features n ON n.layer_id = c.layer_id AND n.id <> c.id AND ST_Intersects(c.geom, n.geom)
WHERE c.layer_id = (SELECT id FROM layers WHERE slug = :'layer')
  AND c.props->>'naam' = :'district'
ORDER BY neighbour;
