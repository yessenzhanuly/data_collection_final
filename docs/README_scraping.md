# Web Scraping (Participant 1)

> **Current status (2026-11-29):** the scraper is implemented and tested locally.
> It has **not** collected data from the live website, because Taginfo's robots.txt
> disallows the `/keys` page. It needs the operator's permission first.

## Website Description
[OpenStreetMap Taginfo](https://taginfo.openstreetmap.org/keys) collects statistics
about the tags used in OpenStreetMap. The *Keys* page lists each key with the number
of objects, nodes, ways and relations that use it, the number of distinct values and
whether a wiki page exists. The site states that its data is licensed under ODbL
("Data © OSM contributors").

## Web Scraping Methodology
The table is created in the browser by JavaScript from `div` elements. Selenium
opens the page in Chrome and reads the rendered DOM.

1. Check robots.txt and stop if the page is disallowed and no permission is declared.
2. Start Chrome with a tall window, so that each table page holds more rows.
3. Wait (explicit wait) until the expected page number and its rows are displayed.
4. Read all cells of the page in one step; take each key from its link.
5. Click *Next*, after a short pause, until 500 records, the last page or the page limit.
6. Stop with an error if a page contains no new keys.
7. Save the records to `data/raw_data.csv`.

The scraper does not call the Taginfo API itself; the page's own JavaScript does.

## Technologies Used
Python 3.10+, Selenium 4, Google Chrome, pytest, and the standard `csv`, `logging`,
`pathlib` and `urllib` modules.

## Installation
Windows (PowerShell), from the project folder:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r docs\requirements_participant1.txt
```

## How to Run

```powershell
python src\scraper.py --log-file logs\scraper.log
```

After the site operator has given permission:

```powershell
python src\scraper.py --permission-note "WHO allowed it, DATE, HOW" --screenshot-dir screenshots --log-file logs\scraper.log
```

All options: `python src\scraper.py --help`.

Tests: `python -m pytest tests -v` (set `RUN_SELENIUM_TESTS=1` to include the real
Chrome test on a local page).

## Dataset Structure
`tag_key, count_all, count_nodes, count_ways, count_relations, unique_values,
in_wiki, scraped_at`. Values are raw, as displayed. See `docs/DATA_CONTRACT.md`.

## Expected Output
`data/raw_data.csv` (UTF-8) with up to 500 records and a log ending in
`Status: SUCCESS`. Without permission the expected result is a
`RobotsDisallowedError`, exit code 1 and no CSV.

## Error Handling

| Situation | Behaviour |
|---|---|
| Slow page | explicit waits, configurable timeout |
| Timeout | logged, `TimeoutException` raised |
| Empty table, site error message, missing column or value | `ScraperError` |
| Repeated page | `ScraperError` |
| Fewer than the minimum records | `ScraperError`, old CSV kept |
| Any error after Chrome starts | browser closed in `finally`, error passed to the caller |

## Integration with Airflow
Import `scrape_keys` from `src/scraper.py` and call it from a Python task. Errors
propagate, so Airflow can mark the task failed and retry. See
`docs/AIRFLOW_INTEGRATION.md`.
