-- Moves one staged Amsterdam layer (staging.ams_<layer>) into layers/features.
--
-- The layer gets the slug "ams-<layer>"; it is created on the first run and kept on
-- later runs, so its id stays stable. Its features are replaced as a whole inside one
-- transaction, so readers never see a half-loaded layer. All source attributes go into
-- props as JSON, so this works for any staged layer whatever its fields; only the
-- geometry and the columns ogr2ogr adds itself are left out.
--
-- Expects psql variables: layer (e.g. stadsdelen) and title. Called by amsterdam_gebieden.sh.

\set slug 'ams-' :layer
\set staged 'ams_' :layer

BEGIN;

INSERT INTO layers (slug, name, kind, source)
VALUES (:'slug', :'title', 'real', 'https://api.data.amsterdam.nl/v1/wfs/gebieden/')
ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, source = EXCLUDED.source;

DELETE FROM features
WHERE layer_id = (SELECT id FROM layers WHERE slug = :'slug');

INSERT INTO features (layer_id, props, geom)
SELECT l.id, to_jsonb(s) - 'geom' - 'ogc_fid' - 'gml_id', s.geom
FROM staging.:"staged" s
CROSS JOIN layers l
WHERE l.slug = :'slug';

COMMIT;

SELECT l.slug, count(f.id) AS features
FROM layers l LEFT JOIN features f ON f.layer_id = l.id
WHERE l.slug = :'slug'
GROUP BY l.slug;
