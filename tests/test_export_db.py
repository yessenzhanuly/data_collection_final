"""Tests for src/export_db.py. They use a tiny SYNTHETIC database."""

from __future__ import annotations

import bz2
import csv
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import export_db  # noqa: E402
import scraper  # noqa: E402


def make_database(path: Path, wiki_flags=(1, 0, 0)) -> Path:
    """Create a database with the columns used from Taginfo's schema."""
    rows = [
        ("name", 20, 5, 14, 1, 9, wiki_flags[0]),
        ("building", 90, 1, 88, 1, 4, wiki_flags[1]),
        (" Odd, key ", 3, 3, 0, 0, 1, wiki_flags[2]),
    ]
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE keys (key TEXT, count_all INT, count_nodes INT, "
            "count_ways INT, count_relations INT, values_all INT, in_wiki INT)"
        )
        connection.executemany("INSERT INTO keys VALUES (?,?,?,?,?,?,?)", rows)
    return path


def read_csv(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_exports_contract_columns_in_order_of_use(tmp_path):
    database = make_database(tmp_path / "taginfo-db.db")
    before = database.read_bytes()

    rows = read_csv(
        export_db.export_keys(database, max_records=3, output_path=tmp_path / "a.csv")
    )

    assert list(rows[0]) == scraper.CSV_FIELDS
    assert [r["tag_key"] for r in rows] == ["building", "name", " Odd, key "]
    assert rows[0]["count_all"] == "90"
    assert rows[0]["unique_values"] == "4"
    assert [r["in_wiki"] for r in rows] == ["-", "✔", "-"]
    assert database.read_bytes() == before


def test_record_limit_and_compressed_input(tmp_path):
    database = make_database(tmp_path / "taginfo-db.db")
    packed = tmp_path / "taginfo-db.db.bz2"
    packed.write_bytes(bz2.compress(database.read_bytes()))

    rows = read_csv(
        export_db.export_keys(packed, max_records=2, output_path=tmp_path / "a.csv")
    )

    assert len(rows) == 2


def test_unfilled_wiki_column_is_left_empty(tmp_path, caplog):
    database = make_database(tmp_path / "db.db", wiki_flags=(0, 0, 0))

    rows = read_csv(
        export_db.export_keys(database, max_records=3, output_path=tmp_path / "a.csv")
    )

    assert {r["in_wiki"] for r in rows} == {""}
    assert "in_wiki is not filled" in caplog.text


def test_too_few_records_keeps_old_file(tmp_path):
    database = make_database(tmp_path / "db.db")
    output = tmp_path / "a.csv"
    output.write_text("old", encoding="utf-8")

    with pytest.raises(scraper.ScraperError, match="at least"):
        export_db.export_keys(database, output_path=output)

    assert output.read_text(encoding="utf-8") == "old"


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        export_db.export_keys(tmp_path / "none.db", output_path=tmp_path / "a.csv")


def test_wrong_database_is_an_error(tmp_path):
    (tmp_path / "empty.db").touch()

    with pytest.raises(sqlite3.OperationalError):
        export_db.export_keys(tmp_path / "empty.db", output_path=tmp_path / "a.csv")


def test_command_line_exit_codes(tmp_path):
    database = make_database(tmp_path / "db.db")
    output = str(tmp_path / "a.csv")

    assert export_db.main([str(database), "--max-records", "2", "--output", output]) == 0
    assert export_db.main([str(tmp_path / "none.db")]) == 1
