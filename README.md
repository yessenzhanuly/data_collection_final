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
