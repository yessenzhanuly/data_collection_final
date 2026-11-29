"""Tests for src/scraper.py.

Unit tests use mock objects: no browser and no network.

The optional Selenium smoke test starts a real Chrome against a small LOCAL
page with SYNTHETIC data (it never contacts Taginfo). Enable it with the
environment variable RUN_SELENIUM_TESTS=1.
"""

from __future__ import annotations

import csv
import io
import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest
from selenium.common.exceptions import TimeoutException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import scraper  # noqa: E402

HEADERS = [
    "key",
    "count_all",
    "count_nodes",
    "count_ways",
    "count_relations",
    "users_all",
    "in_wiki",
    "projects",
    "values_all",
    "prevalent_values",
]
THIN_SPACE = " "  # Taginfo's thousands separator


def make_row(key: str = "building") -> list[dict]:
    """Return the cells of one row in the same form as the browser snapshot."""
    cells = [{"text": "1", "href": None} for _ in HEADERS]
    cells[0] = {"text": key, "href": f"/keys/{key}"}
    cells[1] = {"text": f"1{THIN_SPACE}234{THIN_SPACE}567", "href": None}
    cells[6] = {"text": "✔", "href": f"/keys/{key}#wiki"}
    return cells


def make_snapshot(page: int, keys: list[str], max_page: int = 10) -> dict:
    return {
        "headers": HEADERS,
        "rows": [make_row(key) for key in keys],
        "page": str(page),
        "max_page": str(max_page),
        "no_result": False,
        "error": False,
    }


def make_driver(*snapshots: dict) -> MagicMock:
    """Fake WebDriver that returns the given table snapshots one after another."""
    driver = MagicMock()
    driver.execute_script.side_effect = list(snapshots)
    next_button = driver.find_element.return_value
    next_button.is_displayed.return_value = True
    next_button.is_enabled.return_value = True
    return driver


def collect(driver: MagicMock, max_records: int = 100, max_pages: int = 10):
    return scraper.collect_records(
        driver, max_records=max_records, timeout=1, page_delay=0, max_pages=max_pages
    )


# --- row extraction ---------------------------------------------------------


def test_parse_row_keeps_raw_values():
    record = scraper.parse_row(make_row(), HEADERS, "2026-01-01T00:00:00+00:00")

    assert list(record) == scraper.CSV_FIELDS
    assert record["tag_key"] == "building"
    assert record["count_all"] == f"1{THIN_SPACE}234{THIN_SPACE}567"
    assert record["in_wiki"] == "✔"
    assert record["scraped_at"] == "2026-01-01T00:00:00+00:00"


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/keys/building", "building"),
        ("/keys/addr%3Acity", "addr:city"),
        ("/keys/Name%20X", "Name X"),
        ("/keys/a%2Bb", "a+b"),
        ("/keys/?key=name.en", "name.en"),
        ("/keys/?key=a+b%2Fc%3Dd", "a b/c=d"),
        ("/keys/%D0%B8%D0%BC%D1%8F", "имя"),
        ("/asia:kazakhstan/keys/highway#wiki", "highway"),
        ("/asia:kazakhstan/keys/?key=name%3Dkk.x", "name=kk.x"),
    ],
)
def test_extract_key_preserves_spelling(href, expected):
    assert scraper.extract_key(href) == expected


def test_unexpected_link_is_an_error():
    with pytest.raises(scraper.ScraperError):
        scraper.extract_key("/tags/a=b")


@pytest.mark.parametrize("column", [0, 1])
def test_missing_data_is_an_error(column):
    cells = make_row()
    cells[column] = {"text": "", "href": None}

    with pytest.raises(scraper.ScraperError):
        scraper.parse_row(cells, HEADERS, "now")


def test_missing_column_is_an_error():
    headers = [name if name != "values_all" else "other" for name in HEADERS]

    with pytest.raises(scraper.ScraperError, match="values_all"):
        scraper.parse_row(make_row(), headers, "now")


@pytest.mark.parametrize(
    "cells", [None, [], make_row()[:-1], make_row() + [None], [None] * len(HEADERS)]
)
def test_wrong_number_of_columns_is_an_error(cells):
    with pytest.raises(scraper.ScraperError, match="Incomplete row"):
        scraper.parse_row(cells, HEADERS, "now")


# --- waiting and pagination -------------------------------------------------


def test_empty_table_is_an_error():
    snapshot = make_snapshot(1, [])
    snapshot["no_result"] = True

    with pytest.raises(scraper.ScraperError, match="empty"):
        collect(make_driver(snapshot))


def test_site_error_message_is_an_error():
    snapshot = make_snapshot(1, [])
    snapshot["error"] = True

    with pytest.raises(scraper.ScraperError, match="loading error"):
        collect(make_driver(snapshot))


def test_table_without_rows_times_out():
    driver = MagicMock()
    driver.execute_script.return_value = make_snapshot(1, [])

    with pytest.raises(TimeoutException):
        scraper.wait_for_page(driver, 1, timeout=0.2)


def test_waits_until_new_page_number_appears():
    old = make_snapshot(1, ["a"])
    new = make_snapshot(2, ["b"])

    result = scraper.wait_for_page(make_driver(old, new), 2, timeout=3)

    assert result == new


def test_collects_several_pages():
    driver = make_driver(
        make_snapshot(1, ["a", "b"], max_page=2),
        make_snapshot(2, ["c"], max_page=2),
    )

    records = collect(driver)

    assert [r["tag_key"] for r in records] == ["a", "b", "c"]
    assert driver.find_element.return_value.click.call_count == 1


def test_repeated_page_is_an_error():
    driver = make_driver(
        make_snapshot(1, ["a", "b"]), make_snapshot(2, ["a", "b"])
    )

    with pytest.raises(scraper.ScraperError, match="repeats"):
        collect(driver)


def test_overlap_between_pages_is_skipped():
    driver = make_driver(
        make_snapshot(1, ["a", "b"], max_page=2),
        make_snapshot(2, ["b", "c"], max_page=2),
    )

    assert [r["tag_key"] for r in collect(driver)] == ["a", "b", "c"]


def test_stops_at_record_limit():
    driver = make_driver(make_snapshot(1, ["a", "b", "c"]))

    records = collect(driver, max_records=2)

    assert len(records) == 2
    driver.find_element.assert_not_called()


def test_stops_at_page_limit():
    driver = make_driver(make_snapshot(1, ["a"]), make_snapshot(2, ["b"]))

    records = collect(driver, max_pages=2)

    assert len(records) == 2
    assert driver.find_element.return_value.click.call_count == 1


# --- CSV --------------------------------------------------------------------


def record(key: str) -> dict[str, str]:
    return scraper.parse_row(make_row(key), HEADERS, "2026-01-01T00:00:00+00:00")


def test_save_csv_writes_header_and_utf8(tmp_path):
    path = scraper.save_csv(
        [record("building"), record("a%2Cb")], tmp_path / "new" / "raw_data.csv"
    )

    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.reader(file))
    assert rows[0] == [
        "tag_key",
        "count_all",
        "count_nodes",
        "count_ways",
        "count_relations",
        "unique_values",
        "in_wiki",
        "scraped_at",
    ]
    assert rows[1][0] == "building"
    assert rows[2][0] == "a,b"
    assert rows[1][6] == "✔"
    assert not path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_rerun_replaces_file_and_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "raw_data.csv"
    scraper.save_csv([record("a"), record("b")], path)
    scraper.save_csv([record("c")], path)

    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    assert list(tmp_path.iterdir()) == [path]


def test_empty_result_does_not_overwrite_old_file(tmp_path):
    path = tmp_path / "raw_data.csv"
    path.write_text("old", encoding="utf-8")

    with pytest.raises(ValueError):
        scraper.save_csv([], path)
    assert path.read_text(encoding="utf-8") == "old"


# --- main function ----------------------------------------------------------


@pytest.fixture
def fake_browser(monkeypatch):
    driver = MagicMock()
    monkeypatch.setattr(scraper, "check_robots", lambda *args: None)
    monkeypatch.setattr(scraper, "create_driver", lambda **kwargs: driver)
    return driver


def test_success_returns_path_and_closes_browser(fake_browser, tmp_path):
    fake_browser.execute_script.return_value = make_snapshot(1, ["a", "b"])
    output = tmp_path / "out.csv"

    result = scraper.scrape_keys(max_records=2, output_path=output)

    assert result == str(output)
    assert output.exists()
    fake_browser.quit.assert_called_once()


def test_error_is_raised_and_browser_closed(fake_browser, tmp_path):
    fake_browser.get.side_effect = TimeoutException("slow site")
    output = tmp_path / "out.csv"

    with pytest.raises(TimeoutException):
        scraper.scrape_keys(output_path=output)

    fake_browser.quit.assert_called_once()
    assert not output.exists()


def test_too_few_records_fails_and_keeps_old_file(fake_browser, tmp_path):
    fake_browser.execute_script.return_value = make_snapshot(1, ["a"], max_page=1)
    output = tmp_path / "out.csv"
    output.write_text("old", encoding="utf-8")

    with pytest.raises(scraper.ScraperError, match="at least"):
        scraper.scrape_keys(output_path=output)

    assert output.read_text(encoding="utf-8") == "old"


def test_command_line_returns_error_code(monkeypatch):
    monkeypatch.setattr(scraper, "scrape_keys", MagicMock(side_effect=RuntimeError))

    assert scraper.main([]) == 1


# --- robots.txt -------------------------------------------------------------


def fake_robots(monkeypatch, text: str) -> None:
    monkeypatch.setattr(
        scraper, "urlopen", lambda *args, **kwargs: io.BytesIO(text.encode())
    )


def test_robots_disallow_stops_before_browser_starts(monkeypatch, tmp_path):
    fake_robots(monkeypatch, "User-agent: *\nDisallow: /*/keys\n")
    create_driver = MagicMock()
    monkeypatch.setattr(scraper, "create_driver", create_driver)

    with pytest.raises(scraper.RobotsDisallowedError):
        scraper.scrape_keys(output_path=tmp_path / "out.csv")

    create_driver.assert_not_called()


def test_robots_allow_returns_crawl_delay(monkeypatch):
    fake_robots(monkeypatch, "User-agent: *\nCrawl-delay: 7\nDisallow: /private\n")

    assert scraper.check_robots(scraper.DEFAULT_URL, None, 5) == 7


@pytest.mark.parametrize(
    "rule",
    [
        "Disallow: /",
        "Disallow: /asia:kazakhstan/keys",
        "Disallow: /asia%3Akazakhstan/",
        "Disallow: /*/keys",
        "Disallow: /*keys$",
        "Disallow: /*/api/",  # the page is allowed, the data it loads is not
    ],
)
def test_robots_rules_that_block_the_source(monkeypatch, rule):
    fake_robots(monkeypatch, f"User-agent: *\n{rule}\n")

    with pytest.raises(scraper.RobotsDisallowedError):
        scraper.check_robots(scraper.DEFAULT_URL, None, 5)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "User-agent: *\nDisallow:\n",
        "User-agent: *\nDisallow: /keys\nDisallow: /api\n",  # other paths
        "User-agent: *\nDisallow: /\nAllow: /asia:kazakhstan/\n",
        "User-agent: otherbot\nDisallow: /\n",
        "User-agent: *\nDisallow: /\n\n"
        "User-agent: UniversityDataCollectionProject\nDisallow: /private\n",
    ],
)
def test_robots_rules_that_allow_the_source(monkeypatch, text):
    fake_robots(monkeypatch, text)

    scraper.check_robots(scraper.DEFAULT_URL, None, 5)


def test_rule_for_our_name_wins_over_general_rule(monkeypatch):
    fake_robots(
        monkeypatch,
        "User-agent: *\nAllow: /\n\n"
        "User-agent: UniversityDataCollectionProject\nDisallow: /\n",
    )

    with pytest.raises(scraper.RobotsDisallowedError):
        scraper.check_robots(scraper.DEFAULT_URL, None, 5)


def test_declared_permission_is_logged(monkeypatch, caplog):
    fake_robots(monkeypatch, "User-agent: *\nDisallow: /*/keys\n")

    scraper.check_robots(scraper.DEFAULT_URL, "e-mail from operator", 5)

    assert "e-mail from operator" in caplog.text


@pytest.mark.parametrize("code", [403, 429, 500])
def test_unreadable_robots_is_an_error(monkeypatch, code):
    error = HTTPError("url", code, "error", None, None)
    monkeypatch.setattr(scraper, "urlopen", MagicMock(side_effect=error))

    with pytest.raises(HTTPError):
        scraper.check_robots(scraper.DEFAULT_URL, None, 5)


# --- optional real Selenium smoke test (local page, synthetic data) ---------

LOCAL_PAGE = """<!DOCTYPE html>
<meta charset="utf-8">
<title>LOCAL TEST PAGE - SYNTHETIC DATA</title>
<div id="grid-keys">
  <div class="dt-page"><input><span class="dt-page-max"></span></div>
  <button class="dt-next">next</button>
  <div class="dt-info"></div>
  <div class="dt-table"></div>
</div>
<script>
const names = __HEADERS__;
const total = 230, perPage = 50;
const grid = document.getElementById('grid-keys');
const table = grid.querySelector('.dt-table');
let page = 1;
for (const name of names) {
    table.insertAdjacentHTML('beforeend',
        `<div class="dt-header" data-name="${name}">${name}</div>`);
}
function draw() {
    table.querySelectorAll('.dt-body').forEach(cell => cell.remove());
    const first = (page - 1) * perPage;
    for (let row = 0; row < Math.min(perPage, total - first); row++) {
        names.forEach((name, col) => {
            let html = '<div class="value">1\\u202f000</div><div>1%</div>';
            const link = `/asia:kazakhstan/keys/synthetic%3Akey_${first + row}`;
            if (name === 'key') { html = `<a href="${link}">shown text</a>`; }
            if (name === 'in_wiki') { html = `<a href="${link}#wiki">-</a>`; }
            table.insertAdjacentHTML('beforeend',
                `<div class="dt-body" data-row="${row}" data-col="${col}">${html}</div>`);
        });
    }
    grid.querySelector('input').value = page;
    grid.querySelector('.dt-page-max').textContent = Math.ceil(total / perPage);
}
grid.querySelector('.dt-next').addEventListener('click', () => {
    page += 1;
    setTimeout(draw, 700);   // simulated slow loading
});
setTimeout(draw, 700);
</script>
"""


@pytest.mark.skipif(
    os.getenv("RUN_SELENIUM_TESTS") != "1",
    reason="set RUN_SELENIUM_TESTS=1 to start a real Chrome",
)
def test_real_chrome_on_local_page(tmp_path):
    page = LOCAL_PAGE.replace("__HEADERS__", str(HEADERS))
    (tmp_path / "keys.html").write_text(page, encoding="utf-8")
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        output = scraper.scrape_keys(
            url=f"http://127.0.0.1:{server.server_port}/keys.html",
            max_records=220,
            output_path=tmp_path / "result.csv",
            timeout=20,
            page_delay=0,
        )
    finally:
        server.shutdown()
        server.server_close()

    with open(output, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 220
    assert len({row["tag_key"] for row in rows}) == 220
    assert rows[-1]["tag_key"] == "synthetic:key_219"
    assert rows[0]["count_all"] == f"1{THIN_SPACE}000"
