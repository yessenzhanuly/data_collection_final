# Final Project Report: Web Scraping Part (Participant 1)

Project: Automated Collection and Analysis of OpenStreetMap Geographic Tag Usage
Repository: https://github.com/yessenzhanuly/data_collection_final

## Project Objectives
- Collect structured statistics on OpenStreetMap tag keys from a JavaScript-rendered page.
- Handle dynamic loading and pagination automatically with Selenium.
- Collect about 500 records, enough to keep at least 200 after cleaning.
- Produce a raw CSV file for cleaning, with logging and error handling, callable from Airflow.
- Respect the website's published rules for automated access.

## Selected Website Description
OpenStreetMap Taginfo (https://taginfo.openstreetmap.org/keys) presents statistics
about tags in the OpenStreetMap database. Its *Keys* page is an interactive,
paginated table with sorting and search. The fields used are Key, Objects, Nodes,
Ways, Relations, Values and Wiki.

## Data Collection Methodology
The page structure was studied in the public Taginfo source code
(github.com/taginfo/taginfo, commit cf8d4df). The server sends an empty container
(`div#grid-keys`); JavaScript requests the data and builds the toolbar and the table
from `div` elements. The number of rows per page depends on the window height.

The scraper checks robots.txt, opens the page in Chrome, waits for each table page,
reads it, and clicks *Next* with a pause between pages. It stops at 500 records, at
the last page or at a safety limit. Raw values are kept for the cleaning stage.

## Web Scraping Implementation
- `check_robots`: refuses disallowed pages unless the operator's permission is declared.
- `create_driver`: starts Chrome, headless by default, and adds a project name to the User-Agent.
- `wait_for_page`: explicit wait on the page number shown in the toolbar.
- `parse_row`, `extract_key`: validate rows and preserve the exact key spelling.
- `collect_records`: pagination, record limit, duplicate and repeated-page detection.
- `save_csv`: writes a temporary file and then replaces the target.
- `scrape_keys`: public function; logs the result, closes the browser, re-raises errors.

## Challenges and Solutions

| Challenge | Solution |
|---|---|
| Table is built by JavaScript | Selenium with a real browser |
| No HTML table, only a flat list of `div` cells | group cells by `data-row`, name columns by `data-name` |
| Old rows stay visible while the next page loads | wait for the new page number |
| Cells replaced during reading can become stale | read the whole page in one script call |
| Displayed keys replace some characters (e.g. spaces) | decode the key from the link |
| Thousands separator is a narrow no-break space | keep it, document it in the data contract |
| robots.txt disallows `/keys` | the scraper stops by default; permission must be obtained from the operator |

## Data Collection Results
**Live website:** no data has been collected as of November 29, 2026, because
automated access to `/keys` is disallowed by robots.txt and permission has not been
received.

**Local verification on synthetic data (not project results):**
- 41 of 41 tests passed, including one real-Chrome test on a local test page
  (Linux, Python 3.13, Selenium 4.54, Chrome 153).
- With the real Taginfo front-end code served locally and synthetic rows, the scraper
  read 500 unique records from 6 table pages; keys and checked values matched the
  source rows. The run took about 23 seconds with a 3-second page delay.

**After a permitted live run, fill in:** date, record count, number of pages,
duration, warnings, and one log excerpt and screenshot.

## Use of AI Tools
An AI assistant was used to help write the scraper, tests and documentation.
[State the instructor's permission here: date and how it was confirmed.]
