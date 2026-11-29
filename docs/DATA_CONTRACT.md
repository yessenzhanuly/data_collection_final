# Data Contract: data/raw_data.csv (Participant 1 -> Participant 2)

**Status (2026-11-29):** the primary Selenium scraper successfully collected 500 real records from [Taginfo Kazakhstan](https://taginfo.geofabrik.de/asia:kazakhstan/keys) across six table pages in 65.5 seconds, in headless Chrome on Windows. The generated `data/raw_data.csv` was checked: 500 rows, 500 distinct `tag_key` values, and all eight columns in the agreed order. The final cleaned row count must still be checked by Participant 2 (minimum 200).

The primary producer is `src/scraper.py`. The database exporter is an optional fallback only; it was not used for the submitted collection run and does not satisfy the Selenium scraping requirement. Both producers retain the same column names and order.

| | `src/scraper.py` (Selenium) | `src/export_db.py` (database download) |
|---|---|---|
| Source | `taginfo.geofabrik.de/asia:kazakhstan/keys` | `taginfo-db.db.bz2` from the same site's Sources > Database page |
| Counts and `unique_values` | digits with U+202F separators, or `-` | plain digits, or empty |
| `in_wiki` | `✔` or `-` | `✔`, `-`, or **empty for every row** if the database does not fill it |
| `scraped_at` | start of table reading | time of export, **not** the date of the OSM data (see the export log) |
| Data scope | Kazakhstan extract | Kazakhstan extract (check the downloaded file) |

Cleaning should accept both formats: remove U+202F if present, treat `-` and empty counts as
missing, and treat an empty `in_wiki` as **unknown**, not as "no wiki page".
Actual cell values and missing-value frequencies still need to be validated by Participant 2.

## File format
- CSV, comma separated, standard quoting, CRLF line endings
- UTF-8 **without** BOM, header in the first line
- One row per OSM key; no repeated `tag_key` within a run
- Rows follow the website's table order (expected default: `count_all`, descending)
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
- convert `in_wiki` to 0/1; preserve unknown values as null if present
- validate text without changing the original OSM key spelling (keys may contain spaces,
  non-Latin characters or punctuation; keys are case-sensitive). Do not blindly trim or lowercase keys.
- the live data may change between two page loads; keys seen twice are skipped by
  the scraper and reported as a warning

## Attribution and scope
Data © OpenStreetMap contributors (ODbL). The dataset describes OSM key usage in the Kazakhstan extract, not global usage or a count of distinct geographic objects across all keys. `scraped_at` is the collection time, not the date of the underlying OSM snapshot.
