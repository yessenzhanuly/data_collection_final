# Data Contract: data/raw_data.csv (Participant 1 -> Participant 2)

**Status (2026-11-29):** columns are unchanged. No real file has been produced yet.
It can come from one of two producers; the value formats differ slightly (below).

| | `src/scraper.py` (Selenium) | `src/export_db.py` (database download) |
|---|---|---|
| Source | `taginfo.geofabrik.de/asia:kazakhstan/keys` | `taginfo-db.db.bz2` from the same site's Sources > Database page |
| Counts and `unique_values` | digits with U+202F separators, or `-` | plain digits, or empty |
| `in_wiki` | `✔` or `-` | `✔`, `-`, or **empty for every row** if the database does not fill it |
| `scraped_at` | start of table reading | time of export, **not** the date of the OSM data (see the export log) |
| Data scope | Kazakhstan extract | Kazakhstan extract (check the downloaded file) |

Cleaning must accept both: remove U+202F if present, treat `-` and empty counts as
missing, and treat an empty `in_wiki` as **unknown**, not as "no wiki page".

## File format
- CSV, comma separated, standard quoting, CRLF line endings
- UTF-8 **without** BOM, header in the first line
- One row per OSM key; no repeated `tag_key` within a run
- Rows follow the website's default order: `count_all`, descending
- The file is replaced on every successful run; a failed run keeps the old file

## Columns (in this order)

| Field | Table column (`data-name`) | Raw format | Meaning | Suggested target type |
|---|---|---|---|---|
| `tag_key` | Key (`key`) | text, exact OSM spelling, taken from the link | OSM tag key | TEXT |
| `count_all` | Objects (`count_all`) | digits with U+202F separators, e.g. `1 234 567`; `-` if no value | objects using the key | INTEGER |
| `count_nodes` | Nodes (`count_nodes`) | same | nodes | INTEGER |
| `count_ways` | Ways (`count_ways`) | same | ways | INTEGER |
| `count_relations` | Relations (`count_relations`) | same | relations | INTEGER |
| `unique_values` | Values (`values_all`) | same | distinct values of the key | INTEGER |
| `in_wiki` | Wiki (`in_wiki`) | `✔` (U+2714) or `-` | has at least one wiki page | INTEGER 0/1 |
| `scraped_at` | added by the scraper | ISO 8601 UTC, `YYYY-MM-DDTHH:MM:SS+00:00` | start of table reading; same for all rows of a run | TEXT |

All eight agreed fields exist on the page. `unique_values` is shown there as **Values**.

Not collected (not in the agreed contract): percentages under the counts, Users,
Projects, Prevalent values.

## Reading the file

```python
import pandas as pd

raw = pd.read_csv("data/raw_data.csv", encoding="utf-8", dtype=str, keep_default_na=False)
```

`keep_default_na=False` matters: a key spelled like `NA` or `null` must stay text.

## Left for preprocessing (not done by the scraper)
- remove U+202F and convert counts to integers; decide how to treat `-`
- convert `in_wiki` to 0/1
- normalize text (keys may contain spaces, leading or trailing spaces, non-Latin
  characters or punctuation; keys are case-sensitive)
- the live data may change between two page loads; keys seen twice are skipped by
  the scraper and reported as a warning
