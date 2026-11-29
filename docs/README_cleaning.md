# Cleaning stage (Participant 2): how to run and what the output looks like

`data/raw_data.csv` -> `src/cleaner.py` -> `data/cleaned_data.csv` (+ `data/quality_report.json`, `data/rejected_rows.csv`)

## Run (Windows CMD, from the project root)

```
.venv\Scripts\activate.bat
python -m pip install -r docs\requirements_participant2.txt
python src\cleaner.py --log-file logs\cleaner.log
python src\validator.py data\cleaned_data.csv
python -m pytest tests\test_cleaner.py -v
```

Exit code 0 = success, 1 = failure (for example fewer than 200 valid rows).
`raw_data.csv` is only read, never modified.

## Function for Airflow / Participant 3

```python
import sys
sys.path.insert(0, "/opt/airflow/project/src")   # adjust to the real Docker mount
from cleaner import clean_data

python_callable = clean_data
op_kwargs = {
    "input_path": "/opt/airflow/project/data/raw_data.csv",
    "output_path": "/opt/airflow/project/data/cleaned_data.csv",
    "report_path": "/opt/airflow/project/data/quality_report.json",   # optional
    "rejected_path": "/opt/airflow/project/data/rejected_rows.csv",   # optional
    "min_records": 200,                                                # optional
}
```

* Returns the output path as `str`.
* Raises `validator.DataQualityError` if fewer than `min_records` valid rows remain
  or the cleaned file fails validation. In that case `cleaned_data.csv` is **not written**
  (an older version is left untouched), so with trigger rule `all_success` the loading
  task will not run. `quality_report.json` is written in both cases (`"status": "FAILED"`).
* `validator.validate_cleaned_csv(path)` can be used as a separate Airflow task
  (it raises on any problem).

To read the cleaned file with correct types (this matters for loading into SQLite):

```python
from validator import load_cleaned_csv
df = load_cleaned_csv("data/cleaned_data.csv")   # integer columns are nullable Int64
```

Plain `pd.read_csv` also works, but if `in_wiki` contains empty cells pandas turns the
column into float; `load_cleaned_csv` avoids that. Convert `pd.NA` to `None` before
inserting into SQLite (`df.astype(object).where(df.notna(), None)`).

## Format of `data/cleaned_data.csv`

CSV, comma separated, UTF-8 **without BOM**, header in the first line, LF line endings,
one row per OSM key, **same eight columns in the same order** as `raw_data.csv`.
Row order is the order of the raw file (website order, `count_all` descending).

| Column | Type | Rule |
|---|---|---|
| `tag_key` | TEXT, NOT NULL, unique | Exact OSM spelling. Case and inner/outer spaces are kept. Only control characters, line breaks, zero-width characters and BOM are removed. Compared case-sensitively (`Name` and `name` are different keys). |
| `count_all` | INTEGER, NOT NULL, >= 0 | Plain digits, no separators. |
| `count_nodes` | INTEGER, NOT NULL, >= 0 | Plain digits. |
| `count_ways` | INTEGER, NOT NULL, >= 0 | Plain digits. |
| `count_relations` | INTEGER, NOT NULL, >= 0 | Plain digits. |
| `unique_values` | INTEGER, NOT NULL, >= 0 | Number of distinct values of the key. |
| `in_wiki` | INTEGER 0/1 or NULL | `1` = has a wiki page (raw `✔`), `0` = no wiki page (raw `-`), **empty cell = unknown (NULL)**. |
| `scraped_at` | TEXT, NOT NULL | ISO 8601 in UTC, `YYYY-MM-DDTHH:MM:SS+00:00`. Time the scraping started, not the date of the OSM data. |

Guaranteed for every row: `count_all = count_nodes + count_ways + count_relations`.
At least 200 rows (the real run gives 500).

Example:

```
tag_key,count_all,count_nodes,count_ways,count_relations,unique_values,in_wiki,scraped_at
building,3004434,16398,2986551,1485,204,1,2026-11-29T13:58:11+00:00
```

Interpretation limit (unchanged): one OSM object can have many keys, so `count_all`
must not be summed over keys and called "number of objects".

## Validation rules (what is checked and why)

| # | Rule | Action on violation | Why |
|---|---|---|---|
| 1 | Exactly the 8 agreed columns in the agreed order | stop with `DataQualityError` | contract with the scraper and the loader |
| 2 | `tag_key` not empty after removing invisible characters | reject row (`empty_tag_key`) | key is the identifier |
| 3 | `tag_key` unique (exact, case-sensitive) | keep first, reject others (`duplicate_tag_key`) | one row per key, primary key in SQLite |
| 4 | No missing required value (`-` or empty in a count / `unique_values`, empty date) | reject row (`missing_required_value`) | a count cannot be guessed; filling it would invent data |
| 5 | Every value converts to its type (digits for counts, `✔`/`-` for Wiki, ISO date) | reject row (`invalid_data_type`) | cannot be stored as INTEGER / timestamp |
| 6 | No negative numbers | reject row (`negative_value`) | a count of objects cannot be negative |
| 7 | `count_all = nodes + ways + relations` | reject row (`count_all_mismatch`) | we cannot know which of the four numbers is wrong, so we do not "fix" it |
| 8 | At least `min_records` (200) rows remain | raise `DataQualityError`, do not write output | readiness criterion of the assignment |
| 9 | The written file is read back and re-validated | raise `DataQualityError` | proves the file that the next stage reads is correct |

Rejected rows are never silently lost: they are saved with the original raw values and a
`reason` column in `data/rejected_rows.csv`, and counted in `quality_report.json`.

## `data/quality_report.json`

```
generated_at, input_file, output_file, min_records_required,
status               "SUCCESS" or "FAILED" (+ "error" text)
cleaning_steps       rows_read / rows_kept / rows_removed, removed per reason, cells normalised
before               metrics of raw_data.csv
after                metrics of cleaned_data.csv (re-read from the written file)
summary              the five report metrics, before/after
```

Metric definitions: `duplicates` = extra rows with an already seen `tag_key`;
`invalid_numeric_values` = negative numbers + rows with `count_all` != sum;
`missing_required_values` = missing cells in required columns (`in_wiki` may be NULL);
`invalid_data_types` = cells that cannot be converted to the target type.
