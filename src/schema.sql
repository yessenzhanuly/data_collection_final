CREATE TABLE IF NOT EXISTS osm_tags (
    tag_key TEXT PRIMARY KEY,
    count_all INTEGER NOT NULL CHECK (count_all >= 0),
    count_nodes INTEGER NOT NULL CHECK (count_nodes >= 0),
    count_ways INTEGER NOT NULL CHECK (count_ways >= 0),
    count_relations INTEGER NOT NULL CHECK (count_relations >= 0),
    unique_values INTEGER NOT NULL CHECK (unique_values >= 0),
    in_wiki INTEGER CHECK (in_wiki IN (0, 1)),
    scraped_at TEXT NOT NULL,

    CHECK (
        count_all = count_nodes + count_ways + count_relations
    )
);
