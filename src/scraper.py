"""Selenium scraper for a Taginfo "Keys" table (default: Geofabrik, Kazakhstan).

The table is built in the browser by JavaScript from ``<div>`` elements
(there is no HTML ``<table>``), so a real browser is needed to read it.

Before opening the page the scraper reads the site's robots.txt. If the page
or the data address it loads is disallowed, nothing is scraped unless the caller states that the site
operator has given permission (``permission_note``).

Standalone use:   python src/scraper.py --help
Import (Airflow): from scraper import scrape_keys
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "https://taginfo.geofabrik.de/asia:kazakhstan/keys"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw_data.csv"

# Identifies this project to the website, so its operator can contact us.
USER_AGENT_TOKEN = "UniversityDataCollectionProject"
USER_AGENT = (
    f"{USER_AGENT_TOKEN}/1.0 "
    "(+https://github.com/yessenzhanuly/data_collection_final)"
)

# Selectors taken from the Taginfo source code (web/public/js/taginfo.js).
GRID_SELECTOR = "#grid-keys"
NEXT_BUTTON_SELECTOR = f"{GRID_SELECTOR} .dt-next"

# CSV field name -> value of the "data-name" attribute of the column header.
FIELD_TO_COLUMN = {
    "tag_key": "key",
    "count_all": "count_all",
    "count_nodes": "count_nodes",
    "count_ways": "count_ways",
    "count_relations": "count_relations",
    "unique_values": "values_all",
    "in_wiki": "in_wiki",
}
CSV_FIELDS = [*FIELD_TO_COLUMN, "scraped_at"]

# The tall window makes Taginfo show more rows per page, which means fewer
# page loads and less load on the server.
WINDOW_SIZE = "1920,2600"

# Reads the whole visible table in one step, so it cannot change half-way
# through reading (this avoids StaleElementReferenceException).
SNAPSHOT_SCRIPT = """
const grid = document.querySelector(arguments[0]);
if (!grid) { return null; }
const headers = Array.from(grid.querySelectorAll('.dt-table .dt-header'),
                           header => header.dataset.name);
const rows = [];
for (const cell of grid.querySelectorAll('.dt-table .dt-body')) {
    const row = Number(cell.dataset.row);
    const value = cell.querySelector('.value');
    const link = cell.querySelector('a');
    rows[row] = rows[row] || [];
    rows[row][Number(cell.dataset.col)] = {
        text: (value || cell).textContent,
        href: link ? link.getAttribute('href') : null
    };
}
const pageInput = grid.querySelector('.dt-page input');
const pageMax = grid.querySelector('.dt-page-max');
return {
    headers: headers,
    rows: Array.from(rows),
    page: pageInput ? pageInput.value : '',
    max_page: pageMax ? pageMax.textContent : '',
    no_result: grid.querySelector('.dt-noresult') !== null,
    error: grid.querySelector('.dt-info .bad') !== null
};
"""


class ScraperError(RuntimeError):
    """The website did not behave as the scraper expects."""


class RobotsDisallowedError(ScraperError):
    """robots.txt does not allow automated access to the page."""


def parse_robots(text: str, agent: str) -> tuple[list[tuple[bool, str]], float]:
    """Return the (allowed, path pattern) rules and crawl delay that apply to us.

    A group written for our own name wins over the general ``*`` group.
    """
    groups: list[dict[str, Any]] = []
    reading_names = False
    for line in text.lstrip("\ufeff").splitlines():
        name, separator, value = line.split("#", 1)[0].partition(":")
        name, value = name.strip().lower(), value.strip()
        if not separator:
            continue
        if name == "user-agent":
            if not reading_names:
                groups.append({"agents": [], "rules": [], "delay": 0.0})
            groups[-1]["agents"].append(value.lower())
            reading_names = True
        elif name in ("allow", "disallow", "crawl-delay") and groups:
            reading_names = False
            if name == "crawl-delay":
                if value.replace(".", "", 1).isdigit():
                    groups[-1]["delay"] = float(value)
            elif value:
                groups[-1]["rules"].append((name == "allow", value))

    own = [g for g in groups if agent.lower() in g["agents"]]
    chosen = own or [g for g in groups if "*" in g["agents"]]
    rules = [rule for g in chosen for rule in g["rules"]]
    return rules, max((g["delay"] for g in chosen), default=0.0)


def is_allowed(url: str, rules: list[tuple[bool, str]]) -> bool:
    """Apply robots.txt rules (RFC 9309) to the path of ``url``.

    ``*`` matches any text and a final ``$`` marks the end of the path. The
    longest matching rule wins; if two are equally long, "allow" wins.
    """
    parts = urlsplit(url)
    path = unquote(parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    best = (0, True)
    for allowed, pattern in rules:
        regex = re.escape(unquote(pattern)).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        if re.match(regex, path):
            best = max(best, (len(pattern), allowed))
    return best[1]


def read_robots_with_chrome(robots_url: str, timeout: float, headless: bool) -> str:
    """Read only robots.txt in Chrome if the standard HTTP client times out."""
    driver = create_driver(headless=headless, timeout=timeout, performance_logs=True)
    try:
        driver.get(robots_url)
        if driver.current_url != robots_url:
            raise ScraperError("Unexpected redirect when reading robots.txt")
        responses = []
        for entry in driver.get_log("performance"):
            message = json.loads(entry["message"])["message"]
            params = message.get("params", {})
            if message.get("method") == "Network.responseReceived" and params.get("type") == "Document":
                response = params.get("response", {})
                if response.get("url") == robots_url:
                    responses.append(response)
        if not responses:
            raise ScraperError("Could not verify the robots.txt HTTP response")
        response = responses[-1]
        if response.get("status") != 200 or response.get("mimeType") != "text/plain":
            raise ScraperError(f"Unusable robots.txt response: {response.get('status')}, {response.get('mimeType')}")
        text = driver.find_element(By.TAG_NAME, "body").text
        if not re.search(r"^\s*user-agent\s*:", text, re.I | re.M):
            raise ScraperError("Chrome did not return a recognizable robots.txt")
        logger.info("robots.txt retrieved through Chrome (HTTP 200)")
        return text
    finally:
        driver.quit()


def check_robots(url: str, permission_note: str | None, timeout: float, headless: bool = True) -> float:
    """Stop the run if robots.txt disallows the page or the data it loads.

    ``permission_note`` must only be given when the site operator has really
    allowed this collection. The note is written to the log as a record.

    Returns the Crawl-delay requested by the site (0 if there is none).
    """
    robots_url = urljoin(url, "/robots.txt")
    request = Request(robots_url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except HTTPError as error:
        if error.code == 404:
            logger.info("No robots.txt found at %s", robots_url)
            return 0.0
        raise
    except (URLError, TimeoutError) as error:
        logger.warning("HTTP client could not retrieve robots.txt (%s); trying Chrome", error)
        text = read_robots_with_chrome(robots_url, timeout, headless)

    rules, delay = parse_robots(text, USER_AGENT_TOKEN)
    # The page's JavaScript requests the table rows from this address.
    data_url = urljoin(url.rstrip("/"), "api/4/keys/all")
    blocked = [item for item in (url, data_url) if not is_allowed(item, rules)]
    if not blocked:
        logger.info("robots.txt allows access to %s and %s", url, data_url)
        return delay

    if permission_note and permission_note.strip():
        logger.warning(
            "robots.txt disallows %s. Continuing because the operator's "
            "permission was declared: %s",
            ", ".join(blocked),
            permission_note.strip(),
        )
        return delay

    raise RobotsDisallowedError(
        f"{robots_url} disallows automated access to {', '.join(blocked)}. "
        "Do not scrape without the operator's permission. The official database "
        "download can be converted with src/export_db.py."
    )


def create_driver(headless: bool = True, timeout: float = 30, performance_logs: bool = False) -> WebDriver:
    """Start Chrome. Selenium Manager finds a matching driver automatically.

    Optional environment variables (useful in Docker):
    CHROME_BIN, CHROMEDRIVER_PATH, CHROME_NO_SANDBOX=1.
    """
    options = webdriver.ChromeOptions()
    if performance_logs:
        options.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    if headless:
        options.add_argument("--headless=new")
    options.add_argument(f"--window-size={WINDOW_SIZE}")
    options.add_argument("--lang=en-US")
    options.add_argument("--disable-dev-shm-usage")
    if os.getenv("CHROME_NO_SANDBOX") == "1":
        options.add_argument("--no-sandbox")
    if os.getenv("CHROME_BIN"):
        options.binary_location = os.environ["CHROME_BIN"]

    driver_path = os.getenv("CHROMEDRIVER_PATH")
    service = Service(executable_path=driver_path) if driver_path else Service()

    logger.info("Starting Chrome (headless=%s)", headless)
    driver = webdriver.Chrome(service=service, options=options)
    try:
        driver.set_page_load_timeout(timeout)
        browser_agent = driver.execute_cdp_cmd("Browser.getVersion", {})["userAgent"]
        driver.execute_cdp_cmd(
            "Network.setUserAgentOverride",
            {"userAgent": f"{browser_agent} {USER_AGENT}"},
        )
    except Exception:
        driver.quit()
        raise
    logger.info("Chrome started successfully")
    return driver


def extract_key(href: str) -> str:
    """Return the original OSM key from a link to the key's page.

    The visible text is not used because Taginfo replaces some characters
    (for example, a space is shown as a special symbol). The link keeps the
    exact spelling: ``/keys/addr%3Acity`` or ``/keys/?key=name.en``.
    """
    parts = urlsplit(href)
    query = parse_qs(parts.query, keep_blank_values=True)
    if "key" in query:
        return query["key"][0]
    _, marker, key = parts.path.partition("/keys/")
    if not marker:
        raise ScraperError(f"Unexpected key link: {href!r}")
    return unquote(key)


def parse_row(
    cells: list[dict[str, Any] | None] | None,
    headers: list[str],
    scraped_at: str,
) -> dict[str, str]:
    """Convert the cells of one table row into one CSV record.

    Values are kept exactly as displayed. Cleaning is a later pipeline step.
    """
    if not cells or len(cells) != len(headers) or any(c is None for c in cells):
        found = len(cells) if cells else 0
        raise ScraperError(
            f"Incomplete row: expected {len(headers)} columns, found {found}"
        )

    by_column = dict(zip(headers, cells))
    record: dict[str, str] = {}
    for field, column in FIELD_TO_COLUMN.items():
        if column not in by_column:
            raise ScraperError(f"Column {column!r} is missing from the table")
        cell = by_column[column]
        if field == "tag_key":
            if not cell.get("href"):
                raise ScraperError("The key cell has no link")
            record[field] = extract_key(cell["href"])
        else:
            if not cell.get("text"):
                raise ScraperError(f"Empty value in column {column!r}")
            record[field] = cell["text"]
    record["scraped_at"] = scraped_at
    return record


def wait_for_page(driver: WebDriver, page: int, timeout: float) -> dict[str, Any]:
    """Wait until JavaScript has drawn table page number ``page``.

    Taginfo keeps the old rows on screen while loading and updates the page
    number together with the new rows, so the page number is what we wait for.
    """

    def page_is_ready(current_driver: WebDriver) -> dict[str, Any] | bool:
        snapshot = current_driver.execute_script(SNAPSHOT_SCRIPT, GRID_SELECTOR)
        if not snapshot:
            return False
        if snapshot["error"]:
            raise ScraperError(f"Taginfo reported a table loading error (page {page})")
        if snapshot["no_result"]:
            raise ScraperError("The table is empty")
        if snapshot["page"] == str(page) and snapshot["rows"]:
            return snapshot
        return False

    return WebDriverWait(driver, timeout).until(
        page_is_ready, message=f"Table page {page} did not load in {timeout} seconds"
    )


def collect_records(
    driver: WebDriver,
    max_records: int,
    timeout: float,
    page_delay: float,
    max_pages: int,
) -> list[dict[str, str]]:
    """Read table pages one by one until a stop condition is reached.

    Stop conditions: enough records, last table page, or ``max_pages``.
    A page without any new key is treated as an error.
    """
    scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    records: list[dict[str, str]] = []
    seen_keys: set[str] = set()

    for page in range(1, max_pages + 1):
        snapshot = wait_for_page(driver, page, timeout)
        page_records = [
            parse_row(cells, snapshot["headers"], scraped_at)
            for cells in snapshot["rows"]
        ]

        new_records = []
        for record in page_records:
            if record["tag_key"] not in seen_keys:
                seen_keys.add(record["tag_key"])
                new_records.append(record)

        if not new_records:
            raise ScraperError(f"Page {page} repeats data that was already collected")
        if len(new_records) < len(page_records):
            logger.warning(
                "Page %d: skipped %d keys already collected",
                page,
                len(page_records) - len(new_records),
            )

        added = new_records[: max_records - len(records)]
        records.extend(added)
        logger.info(
            "Page %d of %s: added %d records, total %d",
            page,
            snapshot["max_page"],
            len(added),
            len(records),
        )

        if len(records) >= max_records:
            logger.info("Record limit reached (%d)", max_records)
            return records
        if page >= int(snapshot["max_page"]):
            logger.warning("Last table page reached with %d records", len(records))
            return records
        if page < max_pages:
            time.sleep(page_delay)  # politeness pause, not used to wait for elements
            WebDriverWait(driver, timeout).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, NEXT_BUTTON_SELECTOR))
            ).click()

    logger.warning("Page limit (%d) reached with %d records", max_pages, len(records))
    return records


def save_csv(records: list[dict[str, str]], output_path: str | Path) -> Path:
    """Write records to a UTF-8 CSV file.

    A temporary file is written first and then renamed, so a failed run never
    leaves a half-written file or destroys the previous result.
    """
    if not records:
        raise ValueError("There are no records to save")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(output_path.name + ".tmp")
    try:
        with temporary_path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(records)
        temporary_path.replace(output_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return output_path


def save_screenshot(driver: WebDriver, directory: str | Path, name: str) -> None:
    """Save a screenshot. A failure here is only a warning."""
    try:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        if driver.save_screenshot(str(path)):
            logger.info("Screenshot saved to %s", path)
        else:
            logger.warning("Could not save screenshot to %s", path)
    except (OSError, WebDriverException) as error:
        logger.warning("Could not save screenshot: %s", error)


def scrape_keys(
    url: str = DEFAULT_URL,
    max_records: int = 500,
    output_path: str | Path = DEFAULT_OUTPUT,
    headless: bool = True,
    timeout: float = 30,
    page_delay: float = 3.0,
    max_pages: int = 60,
    min_records: int = 200,
    permission_note: str | None = None,
    screenshot_dir: str | Path | None = None,
) -> str:
    """Scrape the Keys table and save it as CSV.

    Args:
        url: Address of the Taginfo keys page.
        max_records: Stop after this many records.
        output_path: Destination CSV file (overwritten on success only).
        headless: Run Chrome without a visible window.
        timeout: Maximum seconds to wait for a page.
        page_delay: Pause in seconds between table pages.
        max_pages: Safety limit that prevents endless pagination.
        min_records: Fail if fewer records are collected. It is lowered to
            ``max_records`` when ``max_records`` is smaller.
        permission_note: Record of the operator's permission, required only
            when robots.txt disallows the page.
        screenshot_dir: If given, screenshots are saved to this folder.

    Returns:
        The path of the saved CSV file as a string (safe for Airflow XCom).

    Raises:
        Every error is logged and passed to the caller, so Airflow marks the
        task as failed and can retry it.
    """
    if max_records < 1 or max_pages < 1 or timeout <= 0 or page_delay < 0:
        raise ValueError("Invalid limit, timeout or delay")

    started = time.monotonic()
    logger.info("Scraping started: url=%s, max_records=%d", url, max_records)
    try:
        crawl_delay = check_robots(url, permission_note, timeout, headless)
        page_delay = max(page_delay, crawl_delay or 0)
        driver = create_driver(headless=headless, timeout=timeout)
        try:
            logger.info("Opening %s", url)
            driver.get(url)
            records = collect_records(
                driver, max_records, timeout, page_delay, max_pages
            )
            required = min(min_records, max_records)
            if len(records) < required:
                raise ScraperError(
                    f"Only {len(records)} records collected, at least {required} required"
                )
            if screenshot_dir:
                save_screenshot(driver, screenshot_dir, "scraper_success.png")
        except Exception:
            if screenshot_dir:
                save_screenshot(driver, screenshot_dir, "scraper_error.png")
            raise
        finally:
            try:
                driver.quit()
                logger.info("Chrome closed")
            except WebDriverException as error:
                logger.warning("Chrome did not close cleanly: %s", error)

        saved_path = save_csv(records, output_path)
    except TimeoutException as error:
        logger.error("Timeout: %s", error.msg)
        logger.error("Status: FAILED after %.1f s", time.monotonic() - started)
        raise
    except Exception:
        logger.exception("Status: FAILED after %.1f s", time.monotonic() - started)
        raise

    logger.info("Saved %d records to %s", len(records), saved_path.resolve())
    logger.info("Status: SUCCESS in %.1f s", time.monotonic() - started)
    return str(saved_path)


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Read command line options."""
    parser = argparse.ArgumentParser(description="Scrape Taginfo keys.")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--max-records", type=int, default=500)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--page-delay", type=float, default=3.0)
    parser.add_argument("--max-pages", type=int, default=60)
    parser.add_argument("--min-records", type=int, default=200)
    parser.add_argument("--no-headless", action="store_true", help="show the browser")
    parser.add_argument(
        "--permission-note",
        help="only if the site operator allowed it: who, when and how",
    )
    parser.add_argument("--screenshot-dir", type=Path)
    parser.add_argument("--log-file", type=Path, help="also write the log to a file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point. Returns the process exit code."""
    args = parse_arguments(argv)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if args.log_file:
        args.log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )

    try:
        scrape_keys(
            url=args.url,
            max_records=args.max_records,
            output_path=args.output,
            headless=not args.no_headless,
            timeout=args.timeout,
            page_delay=args.page_delay,
            max_pages=args.max_pages,
            min_records=args.min_records,
            permission_note=args.permission_note,
            screenshot_dir=args.screenshot_dir,
        )
    except Exception:
        return 1  # details are already in the log
    return 0


if __name__ == "__main__":
    sys.exit(main())
