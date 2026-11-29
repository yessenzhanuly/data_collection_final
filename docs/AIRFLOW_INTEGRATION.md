# Integration notes for Participant 4

**Source changed:** the default `url` is now
`https://taginfo.geofabrik.de/asia:kazakhstan/keys`. Its robots.txt has not been
verified yet. The scraper checks it at run time and fails before Chrome starts if
access is disallowed or the file cannot be read. The `scrape_keys` signature is
unchanged.

## Call

```python
import os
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
    "permission_note": os.getenv("TAGINFO_PERMISSION_NOTE"),  # normally unset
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
| `permission_note` | None | record of operator permission |
| `screenshot_dir` | None | folder for success/error screenshots |

- **Returns** the CSV path as `str` (stored in XCom).
- **Raises** on every failure: `TimeoutException`, `ScraperError`,
  `RobotsDisallowedError`, network, browser and file errors.
- Uses the standard `logging` module, so messages appear in the task log.
- A failed run does not overwrite the previous CSV.

## Fallback: database export (no scraping)

Use it only if scraping is not allowed. Someone downloads the database by hand once;
the task converts that local file. It has the same return value and error behaviour.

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
- the cleaning task should depend on the scraping task

## Docker
- Python 3.10+ and `selenium` (see `requirements_participant1.txt`)
- the image needs Chrome or Chromium **and a ChromeDriver of the same major version**
  (on Debian images: packages `chromium` and `chromium-driver`)
- environment variables read by the scraper:
  `CHROME_BIN=/usr/bin/chromium`, `CHROMEDRIVER_PATH=/usr/bin/chromedriver`,
  `CHROME_NO_SANDBOX=1` (only if Chrome cannot start its sandbox in the container)
- the Airflow user must be able to write to the output folder

Not tested yet: Docker and Airflow. Tested: import and direct calls on Linux,
Python 3.13, Selenium 4.54.
