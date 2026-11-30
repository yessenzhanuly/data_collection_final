SELECT tag_key, count_all
FROM osm_tags
ORDER BY count_all DESC
LIMIT 10;

SELECT tag_key, count_nodes
FROM osm_tags
ORDER BY count_nodes DESC
LIMIT 10;

SELECT tag_key, count_ways
FROM osm_tags
ORDER BY count_ways DESC
LIMIT 10;


SELECT tag_key, count_relations
FROM osm_tags
ORDER BY count_relations DESC
LIMIT 10;


SELECT tag_key, unique_values
FROM osm_tags
ORDER BY unique_values DESC
LIMIT 10;

SELECT
    COUNT(*) AS known_records,
    SUM(CASE WHEN in_wiki = 1 THEN 1 ELSE 0 END)
        AS documented_keys,
    SUM(CASE WHEN in_wiki = 0 THEN 1 ELSE 0 END)
        AS undocumented_keys,
    ROUND(
        100.0 * SUM(CASE WHEN in_wiki = 1 THEN 1 ELSE 0 END)
        / NULLIF(COUNT(in_wiki), 0),
        2
    ) AS documentation_percentage
FROM osm_tags;


SELECT
    'Nodes' AS element_type,
    SUM(count_nodes) AS total_usage,
    SUM(CASE WHEN count_nodes > 0 THEN 1 ELSE 0 END)
        AS keys_used
FROM osm_tags

UNION ALL

SELECT
    'Ways',
    SUM(count_ways),
    SUM(CASE WHEN count_ways > 0 THEN 1 ELSE 0 END)
FROM osm_tags

UNION ALL

SELECT
    'Relations',
    SUM(count_relations),
    SUM(CASE WHEN count_relations > 0 THEN 1 ELSE 0 END)
FROM osm_tags;

SELECT COUNT(*) AS total_records
FROM osm_tags;
