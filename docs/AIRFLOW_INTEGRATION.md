# Integration notes for Participant 4

**Primary source:** `https://taginfo.geofabrik.de/asia:kazakhstan/keys`.

**Verified on 2026-11-29 (Windows, Python 3.12.1):** the direct Selenium run in headless mode collected 500 real records from six pages in 65.5 seconds. CSV verification confirmed 500 unique keys and all eight expected columns. The local pytest run reported 61 passed, 1 skipped, 0 failed. The skipped test uses Chrome on a local fixture; the separate live-site run succeeded.

**Use the updated `src/scraper.py`.** The `scrape_keys` public signature and CSV contract are unchanged. The scraper checks `robots.txt` at run time using the HTTP client; on a network error it can retrieve the file through Chrome, verify the response and apply the same rules. The successful Windows runs logged that the regional page and its table data path were allowed by the matching rules. This is not a separate grant of permission from the operator. If access is disallowed or rules cannot be read and verified, the task must fail rather than skip the check. Chrome may start to read `robots.txt` before the actual scraping browser starts.

## Call

```python
import sys

sys.path.insert(0, "/opt/airflow/project/src")  # adjust to your mount point
from scraper import scrape_keys

# arguments for your PythonOperator
python_callable = scrape_keys
op_kwargs = {
    "output_path": "/opt/airflow/project/data/raw_data.csv",
    "max_records": 500,
    "headless": True,
    "timeout": 60,
}
```

| Parameter | Default | Meaning |
|---|---|---|
| `url` | Taginfo keys page | page to scrape |
| `max_records` | 500 | record limit |
| `output_path` | `<project>/data/raw_data.csv` | destination |
| `headless` | True | no browser window |
| `timeout` | 30 | seconds per wait |
| `page_delay` | 3.0 | pause between pages |
| `max_pages` | 60 | pagination safety limit |
| `min_records` | 200 | fail below this number |
| `permission_note` | None | leave unset unless explicit operator permission has actually been obtained |
| `screenshot_dir` | None | folder for success/error screenshots |

- **Returns** the CSV path as `str` (stored in XCom).
- **Raises** on every failure: `TimeoutException`, `ScraperError`,
  `RobotsDisallowedError`, network, browser and file errors.
- Uses the standard `logging` module, so messages appear in the task log.
- A failed run does not overwrite the previous CSV. Downstream tasks must depend on a successful scrape (default `all_success`), so they do not process a stale CSV after a failed collection.
- Use the same mounted data directory in scraping, cleaning and loading tasks. The cleaner must confirm at least 200 valid records before loading.

## Fallback: database export (no scraping)

The optional exporter was not used for the successful collection run. Use only as a separate fallback for testing with a manually downloaded official database; it is not a replacement for the required Selenium task. It has the same return value and error behaviour. Do not automatically substitute it for a failed scraping task in the assessed DAG.

```python
from export_db import export_keys

python_callable = export_keys
op_kwargs = {
    "database_path": "/opt/airflow/project/data/taginfo-db.db.bz2",
    "output_path": "/opt/airflow/project/data/raw_data.csv",
}
```

Re-running it on the same file gives the same rows with a new `scraped_at`.

## Recommended DAG settings (your decision)
- schedule once a day (`@daily`), `catchup=False`, `max_active_runs=1`
- `retries=2`, `retry_delay` of 10 minutes or more, `execution_timeout` of 20 minutes
- task order: `scrape_data` → `clean_data` → `load_to_sqlite` (with any validation/analysis tasks as agreed)
- confirm the full DAG completes successfully and retain task logs as evidence; the standalone scraper log is not an Airflow run
- retry transient network failures; do not use retries or alternate producers to bypass a confirmed access restriction

## Docker
- Python 3.10+ and `selenium` (see `requirements_participant1.txt`)
- the image needs Chrome or Chromium **and a ChromeDriver of the same major version**
  (on Debian images: packages `chromium` and `chromium-driver`)
- environment variables read by the scraper:
  `CHROME_BIN=/usr/bin/chromium`, `CHROMEDRIVER_PATH=/usr/bin/chromedriver`,
  `CHROME_NO_SANDBOX=1` (only if Chrome cannot start its sandbox in the container)
- the Airflow user must be able to write to the output folder
- the task container needs outbound HTTPS connectivity, DNS and access to the source website; verify the robots.txt check and the real Selenium run inside the container
- use the updated scraper and install its Selenium dependency in the Airflow worker environment; the Chrome-based robots.txt fallback also requires a working browser and driver

**Verification boundary:** the standalone Windows run is confirmed by the supplied logs and CSV summary. Docker, Airflow and the full scrape → clean → load DAG have not yet been verified. Participant 4 must test them in the actual execution environment. Earlier Linux tests were reported for the previous scraper version.
