# Final Project Report: Data Cleaning and Preprocessing (Participant 2)

Project: Automated Collection and Analysis of OpenStreetMap Geographic Tag Usage
Repository: https://github.com/yessenzhanuly/data_collection_final

## Objectives
- Turn the raw scraped table (`data/raw_data.csv`) into a clean, correctly typed dataset (`data/cleaned_data.csv`) that can be loaded into SQLite.
- Detect and remove duplicates, missing, invalid and inconsistent values without changing the meaning of the data.
- Measure data quality before and after cleaning and save the result (`data/quality_report.json`).
- Guarantee at least 200 valid records; otherwise stop the pipeline before loading.

## Input data
The raw file has 500 rows (one OpenStreetMap key per row) and eight columns:
`tag_key`, `count_all`, `count_nodes`, `count_ways`, `count_relations`, `unique_values`, `in_wiki`, `scraped_at`.
Everything in it is text. Before writing the cleaner the file was profiled. Findings:
- the counts are written with the narrow no-break space U+202F as thousands separator (for example `3 004 434`), so they cannot be converted to numbers directly; 511 cells contain such separators;
- `in_wiki` is a check mark `✔` (453 rows) or `-` (47 rows), not a number;
- there were no empty cells, no `-` in the count columns, no repeated keys, no negative numbers, and `count_all` equals `count_nodes + count_ways + count_relations` in all 500 rows.

So the real dataset is already consistent; the main work is type conversion. The cleaner nevertheless handles all the other problems (checked with synthetic data in the tests), because the Airflow pipeline will scrape the website again and the live data may differ.

## Methodology and implementation
Modules: `src/cleaner.py` (cleaning), `src/validator.py` (parsing rules and quality checks), `tests/test_cleaner.py` (48 tests).

**Reading.** `pandas.read_csv(dtype=str, keep_default_na=False)`: nothing is converted automatically, and a key spelled `NA` or `null` stays text instead of becoming a missing value.

**Cleaning steps** (function `clean_dataframe`, one pass over the rows):
1. `tag_key`: only control characters, line breaks, zero-width characters and BOM are removed. Spaces and letter case are **not** changed, because in OSM `Name` and `name` are different keys and a space can be part of a key.
2. Duplicates: a row whose `tag_key` was already seen (exact, case-sensitive comparison) is removed; the first occurrence is kept.
3. Counts and `unique_values`: separators (U+202F, ordinary and no-break spaces) are removed and the text is converted to an integer. `-` or empty means missing. Text that is not a number is an invalid type.
4. `in_wiki`: `✔` -> 1, `-` -> 0, empty -> NULL ("unknown", not "no wiki page").
5. `scraped_at`: parsed as ISO 8601 and written as UTC `YYYY-MM-DDTHH:MM:SS+00:00`.
6. Missing required values: the row is removed. A count cannot be guessed, and imputing a number would invent data. Only `in_wiki` may stay NULL.
7. Negative numbers: the row is removed.
8. Consistency: `count_all` must equal `count_nodes + count_ways + count_relations`. A row that breaks this is removed and reported, not "repaired", because it is unknown which of the four numbers is wrong.
9. Every removed row is saved with its original values and a reason in `data/rejected_rows.csv`.

**Writing.** The result is written as UTF-8 CSV (no BOM, LF endings) through a temporary file, then the file is read back and validated with `validator.validate_cleaned_csv`, and only then moved to `data/cleaned_data.csv`. If the file does not pass, or fewer than 200 rows remain, `DataQualityError` is raised and the output file is not created; with Airflow trigger rule `all_success` the loading task does not run.

## Validation rules
See `docs/README_cleaning.md` (table of 9 rules with the action and the reason for each). In short: eight columns in the agreed order; unique non-empty key; no missing required fields; correct types; no negative numbers; consistent counts; at least 200 rows.

## Data Quality Report (real data)

| Metric | Before cleaning | After cleaning |
|---|---|---|
| Records | 500 | 500 (minimum 200) |
| Duplicates | 0 | 0 |
| Invalid numeric values | 0 | 0 |
| Missing values in required fields | 0 | 0 |
| Invalid data types | 0 | 0 |

"Invalid data types" before cleaning counts cells that cannot be converted at all. The text format `3 004 434` can be converted after removing the separator, so it is counted as a conversion, not as an error: the 511 separator cells and 500 `in_wiki` symbols were converted, and the column types changed from text to INTEGER.

| Column | Before | After |
|---|---|---|
| `count_all`, `count_nodes`, `count_ways`, `count_relations`, `unique_values` | TEXT, e.g. `3 004 434` | INTEGER, e.g. `3004434` |
| `in_wiki` | TEXT `✔` / `-` | INTEGER 1 (453 rows) / 0 (47 rows) |
| `scraped_at` | TEXT | TEXT, normalised ISO 8601 UTC |
| `tag_key` | TEXT | TEXT, unchanged (500 distinct keys) |

The full numbers (before and after, per column) are in `data/quality_report.json`.

## Testing
`tests/test_cleaner.py`: 48 tests, all passing. They cover cell parsing; separators; `-`/empty values; duplicates (and keys that differ only by case); preservation of key spelling (`NA`, `null`, leading/trailing spaces, Cyrillic); control characters in keys; missing, invalid, negative and inconsistent values; `in_wiki` unknown; the 200-row threshold (199 fails, 200 passes, duplicates do not count); a failed run keeps the previous output; CSV format (no BOM, no U+202F); the validator on deliberately broken tables; and an integration test on the real `raw_data.csv`.

## Results and limitations
- Result: `data/cleaned_data.csv` with 500 unique, correctly typed records; the readiness criterion (at least 200 valid unique records) is met with margin.
- The quality of the real data was already high, so before/after counters are equal. The cleaner's behaviour on dirty data is demonstrated by the tests, not by this dataset.
- Rows are removed rather than repaired; this keeps the dataset honest but loses a row if one of its numbers is damaged.
- Data (c) OpenStreetMap contributors (ODbL). The statistics describe key usage in the Kazakhstan extract and are not counts of distinct geographic objects.
