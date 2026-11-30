## Web Scraping (part 1)

**Status (November 29, 2026):** Live web scraping was successfully completed on Windows using Selenium and Google Chrome. The scraper collected 500 real records from Taginfo Kazakhstan.

### Website Description

[OpenStreetMap Taginfo Kazakhstan](https://taginfo.geofabrik.de/asia:kazakhstan/keys) provides statistics on OpenStreetMap tag usage in Kazakhstan. Its dynamically rendered Keys page displays the number of objects, nodes, ways and relations using each key, the number of distinct values, and Wiki documentation availability.

Data © OpenStreetMap contributors (ODbL). See [OpenStreetMap copyright and licensing](https://www.openstreetmap.org/copyright).

### Web Scraping Methodology

The table is rendered by JavaScript. Selenium opens the page in Chrome and extracts data from the rendered DOM rather than calling the Taginfo data API directly.

1. Retrieve and evaluate `robots.txt` for the target page and its data endpoint. If the standard HTTP client encounters a connection error, use Chrome as a fallback to retrieve and verify the file. Stop if applicable rules disallow access or the rules cannot be retrieved and evaluated.
2. Start Chrome in headless or visible mode.
3. Use explicit waits to detect the expected page number and loaded rows.
4. Extract table cells and preserve original OSM key spelling using the key links.
5. Navigate to the next page with a minimum default delay of three seconds between pages, respecting a longer crawl delay when specified.
6. Detect repeated pages and skip already collected keys. Stop at the record limit, last page or configured page limit.
7. Save the collected records to `data/raw_data.csv` in UTF-8 encoding and close the browser.

### Technologies Used

- Python 3.12.1 (tested on Windows)
- Selenium 4 and Google Chrome
- pytest
- Python standard libraries: `csv`, `logging`, `pathlib`, `urllib` and others

### Installation

Install Python and Google Chrome. From the repository root in Windows Command Prompt (CMD):

```cmd
py -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r docs\requirements_participant1.txt
```

For PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead.

### How to Run

Run the scraper from the repository root:

```cmd
python src\scraper.py --max-records 500 --screenshot-dir screenshots --log-file logs\scraper.log
```

Chrome runs in headless mode by default. Add `--no-headless` to display the browser. Use `python src\scraper.py --help` to view all supported options. A run stops if access is disallowed by the applicable robots.txt rules; do not bypass this check.

Run the test suite:

```cmd
python -m pytest tests -v
```

To include the optional local Chrome integration test in CMD:

```cmd
set RUN_SELENIUM_TESTS=1
python -m pytest tests -v
set RUN_SELENIUM_TESTS=
```

### Dataset Structure

| Field | Description |
|---|---|
| `tag_key` | Original OSM key |
| `count_all` | Total objects using the key |
| `count_nodes` | Nodes using the key |
| `count_ways` | Ways using the key |
| `count_relations` | Relations using the key |
| `unique_values` | Number of distinct values |
| `in_wiki` | Wiki documentation availability |
| `scraped_at` | Collection timestamp in ISO 8601 UTC format |

Raw values are preserved for the cleaning stage. See `docs/DATA_CONTRACT.md` for field formats and preprocessing requirements.

### Execution Results

The live headless Selenium run on November 29, 2026 completed successfully on Windows. The CSV was checked for record count, unique keys and column names.

| Metric | Observed result |
|---|---|
| Records collected | 500 |
| Unique keys | 500 |
| Duplicate keys | 0 |
| CSV columns | 8 |
| Table pages processed | 6 |
| Total execution time | 65.5 seconds |
| Execution status | SUCCESS |
| Test suite | 61 passed, 1 skipped, 0 failed |

The skipped test was the optional Chrome test on a local fixture. Live Chrome scraping was separately demonstrated by the successful 500-record run. These results do not establish that the cleaned dataset or the Airflow DAG has passed its own validation.

### Output Files

- `data/raw_data.csv` — collected dataset and input to Participant 2.
- `screenshots/scraper_success.png` — screenshot captured during the successful run.
- `logs/scraper.log` — local execution log containing page counts and final status.

### Error Handling

| Situation | Behaviour |
|---|---|
| HTTP connection error while retrieving robots.txt | Try retrieving and verifying robots.txt using Chrome |
| Applicable robots.txt restriction or unrecoverable access-check error | Stop the run |
| Slow page or timeout | Explicit waits, configurable timeout and error logging |
| Empty table, missing column or missing required value | Raise `ScraperError` |
| Repeated page with no new keys | Raise `ScraperError` |
| Insufficient collected records | Raise `ScraperError` and preserve the previous CSV |
| Failure after Chrome starts | Close the browser and propagate the error |

### Integration with Airflow

The `scrape_keys` function in `src/scraper.py` can be imported and called by an Airflow Python task. It accepts configurable URL, output path, record limit, headless mode and timeout. It returns the saved CSV path on success and propagates exceptions on failure so that Airflow can mark the task failed and apply its retry policy.

The cleaning task should depend on successful completion of the scraping task. See `docs/AIRFLOW_INTEGRATION.md` for integration parameters. The complete Airflow and Docker execution remains to be verified by Participant 4.


## Data Cleaning (part 2)

Status (November 29, 2026): `data/raw_data.csv` was cleaned and validated on Windows. All 500 records passed the checks.

### Methodology
`src/cleaner.py` reads `data/raw_data.csv` as text and cleans it row by row:

- removes thousands separators (U+202F) and converts counts to integers;
- converts Wiki `✔` / `-` to 1 / 0; an empty value stays NULL (unknown);
- removes duplicate keys (exact, case-sensitive), keeping the first;
- rejects rows with missing, invalid or negative values, or where `count_all` differs from nodes + ways + relations;
- keeps OSM key spelling unchanged (case and spaces are significant).

`src/validator.py` measures data quality before and after cleaning and re-checks the written file.
If fewer than 200 valid records remain, an exception is raised and `cleaned_data.csv` is not written, so the loading step does not run.

### How to Run
```
python -m pip install -r docs\requirements_participant2.txt
python src\cleaner.py --log-file logs\cleaner.log
python -m pytest tests\test_cleaner.py -v
```

### Results
| Metric | Before | After |
|---|---|---|
| Records | 500 | 500 |
| Duplicates | 0 | 0 |
| Invalid numeric values | 0 | 0 |
| Missing required values | 0 | 0 |
| Invalid data types | 0 | 0 |

Tests: 48 passed (`tests/test_cleaner.py`).

### Output Files
- `data/cleaned_data.csv` — cleaned dataset, input to Participant 3.
- `data/quality_report.json` — quality statistics before and after.
- `data/rejected_rows.csv` — removed rows with the reason (header only if nothing was removed).

See `docs/README_cleaning.md` for the file format, validation rules and the `clean_data` function for Airflow.


## SQLite Database & Data Analysis (part 3)

**Status (November 30, 2026):** `data/cleaned_data.csv` was loaded into the SQLite database `data/output.db`. All 500 records were inserted; a repeated load produced the same 500 records without duplicates. SQL analysis and visualizations were generated from the database.

### Methodology

`src/loader.py` loads the cleaned dataset (not the raw CSV) into SQLite:

- reads `data/cleaned_data.csv` and checks that the columns match the data contract (8 columns in fixed order);
- converts counts to integers, `in_wiki` to 1 / 0 and an empty value to NULL (unknown);
- re-checks the data before loading: non-negative counts, non-empty `tag_key`, `count_all` = nodes + ways + relations, unique keys and at least 200 records;
- creates the table from `src/schema.sql` if it does not exist;
- replaces the previous snapshot atomically in one transaction (`DELETE` + `INSERT`). If any error occurs, the transaction is rolled back, the old data is kept and the exception is raised, so an Airflow task fails.

`src/analysis.py` runs the analytical SQL queries and saves the results; `src/visualization.py` builds charts with matplotlib. All queries are also available in `src/queries.sql`.

### Database Schema

Table `osm_tags` (`src/schema.sql`):

| Column | Type | Constraints |
|---|---|---|
| `tag_key` | TEXT | PRIMARY KEY |
| `count_all` | INTEGER | NOT NULL, ≥ 0 |
| `count_nodes` | INTEGER | NOT NULL, ≥ 0 |
| `count_ways` | INTEGER | NOT NULL, ≥ 0 |
| `count_relations` | INTEGER | NOT NULL, ≥ 0 |
| `unique_values` | INTEGER | NOT NULL, ≥ 0 |
| `in_wiki` | INTEGER | 0, 1 or NULL (unknown) |
| `scraped_at` | TEXT | NOT NULL, ISO 8601 UTC |

Table-level check: `count_all = count_nodes + count_ways + count_relations`. The database stores the latest snapshot only; one row per OSM key.

### How to Run

From the repository root, after the cleaning step:

```cmd
python -m pip install matplotlib
python src\loader.py
python src\analysis.py
python src\visualization.py
```

`loader.py` uses only the Python standard library (`sqlite3`, `csv`); matplotlib is needed only for the charts. The database can also be queried directly, for example with `sqlite3 data\output.db < src\queries.sql` or DB Browser for SQLite.

### Research Questions and Results

Results below are taken from `data/output.db` (500 keys, Taginfo Kazakhstan, collected on November 29, 2026).

**1. Top 10 keys by total usage (`count_all`)**

| # | Key | Objects |
|---|---|---|
| 1 | `building` | 3,004,434 |
| 2 | `addr:housenumber` | 1,311,615 |
| 3 | `addr:street` | 1,261,726 |
| 4 | `highway` | 722,348 |
| 5 | `addr:country` | 712,177 |
| 6 | `addr:city` | 653,120 |
| 7 | `power` | 403,429 |
| 8 | `building:levels` | 396,533 |
| 9 | `name` | 238,856 |
| 10 | `natural` | 225,167 |

**2. Most used keys by element type**

| Element type | Top 3 keys |
|---|---|
| Nodes | `power` (371,835), `name` (73,034), `highway` (40,378) |
| Ways | `building` (2,986,551), `addr:housenumber` (1,292,469), `addr:street` (1,239,212) |
| Relations | `type` (27,754), `restriction` (9,939), `name` (8,826) |

**3. Keys with the most distinct values:** `name` (100,094), `name:ru` (34,805), `addr:street` (28,586), `addr:housenumber` (26,868), `name:kk` (16,261).

**4. Wiki documentation:** `in_wiki` is known for all 500 keys; 453 are documented (90.6%) and 47 are not.

**5. Usage by element type**

| Element type | Sum of usages across keys | Keys used with this type |
|---|---|---|
| Nodes | 1,166,422 | 437 |
| Ways | 9,789,978 | 471 |
| Relations | 119,675 | 343 |

### Key Findings

- Mapping in Kazakhstan is dominated by buildings and addresses: `building` and the `addr:*` keys take 5 of the top 6 places, and almost all of their usage is on ways (building outlines).
- `power` is the leading key on nodes, most likely because power line towers and poles are mapped as points.
- Name keys (`name`, `name:ru`, `name:kk`, `name:en`) have the most distinct values, which shows multilingual naming (Russian and Kazakh).
- Ways account for most of the key usage, nodes are second, relations are a small share.
- 90.6% of the collected keys are documented in the OSM Wiki.

**Interpretation limits:** one OSM object can have several keys, so the sum of `count_all` across keys is not the number of unique objects. The results describe the 500 collected keys from Taginfo Kazakhstan, not all tags or objects in the country.

### Output Files

- `data/output.db` — SQLite database, table `osm_tags`.
- `src/schema.sql` — table creation script.
- `src/queries.sql` — analytical SQL queries.
- `results/analysis_results.txt` — all query results in one text report.
- `results/top_10_osm_keys.csv`, `top_10_nodes.csv`, `top_10_ways.csv`, `top_10_relations.csv`, `top_10_unique_values.csv`, `wiki_documentation.csv`, `element_distribution.csv` — results of each query.
- `results/top_10_keys.png` — bar chart of the 10 most used keys.
- `results/element_distribution.png` — usage by element type.

### Integration with Airflow

The `load_database()` function in `src/loader.py` can be called by the `load_to_sqlite` task after `clean_data` succeeds; `run_analysis()` and `create_visualizations()` can run as the next tasks. `load_database()` raises an exception on invalid data or a database error, so Airflow marks the task failed and the old database snapshot remains unchanged.


## Pipeline Automation and Integration (part 4)

The `taginfo_kazakhstan` DAG runs these tasks in order:

1. `scrape_data` collects up to 500 keys with headless Chromium and writes `data/raw_data.csv`.
2. `clean_data` writes `data/cleaned_data.csv`, quality statistics and the rejected rows file.
3. `validate_data` requires at least 200 valid, unique keys before loading.
4. `load_to_sqlite` replaces the SQLite snapshot and logs its row count and unique key count.
5. `analyze_data` generates the SQL reports and charts under `results/`.

Airflow schedules one run per day in UTC, skips historical intervals and allows one active
run at a time. Each task requires all its upstream tasks to succeed. A transient failure
can be retried twice at ten-minute intervals. A robots.txt denial fails the scrape
immediately.

### Run with Docker Desktop

Open Docker Desktop with Linux containers and run these commands from the repository root
in PowerShell. The first build downloads Airflow, Chromium and Python dependencies.

```powershell
docker compose up --build -d
docker compose logs -f airflow
```

Once `standalone` prints its admin credentials, open <http://localhost:8080>.
Keep the password out of screenshots. Press Ctrl+C to stop following the logs.
The DAG starts paused so you can inspect it before starting collection.

```powershell
docker compose exec airflow airflow dags list-import-errors
docker compose exec airflow airflow dags list
```

Open `taginfo_kazakhstan` in the Airflow UI. If a scheduled run is already starting
after you unpause, use that run for verification. Otherwise trigger one run from the UI.
Wait for all five tasks to succeed and check their logs. The browser needs access to
Taginfo Kazakhstan and the project directory needs to be writable by the container.

The repository is bind-mounted at `/opt/taginfo`. DAG runs and task logs are kept in the
`airflow-state` volume. `docker compose down` stops the environment and preserves that
volume. The generated CSV, SQLite snapshot and charts remain in the repository folder.

### Evidence for the defense

- Save a screenshot of Graph View showing all five successful tasks for the same run.
- Save the scrape, validation and load logs showing the collected, validated and inserted
  counts. Save the analysis log showing the output directory.
- Open `data/output.db` and run the query below. Its counts should match the load task log.
- Point out what would happen if validation rejected the dataset. The load task would be
  blocked because its upstream task must succeed.

```sql
SELECT COUNT(*) AS rows, COUNT(DISTINCT tag_key) AS unique_keys FROM osm_tags;
```
