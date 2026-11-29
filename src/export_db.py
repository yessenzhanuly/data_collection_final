"""Create data/raw_data.csv from the official Taginfo database download.

This is the fallback for sites where automated page access is not allowed or
not confirmed. It does not use the network and it is not web scraping: download
``taginfo-db.db.bz2`` yourself from the site's Sources > Database page, e.g.
https://taginfo.geofabrik.de/asia:kazakhstan/sources/db

Standalone use:   python src/export_db.py path/to/taginfo-db.db.bz2
Import (Airflow): from export_db import export_keys
"""

from __future__ import annotations

import argparse
import bz2
import logging
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from scraper import DEFAULT_OUTPUT, ScraperError, save_csv

logger = logging.getLogger(__name__)

KEYS_QUERY = """
    SELECT key, count_all, count_nodes, count_ways, count_relations,
           values_all, in_wiki
    FROM keys
    ORDER BY count_all DESC, key
    LIMIT ?
"""


def read_keys(database: Path, max_records: int) -> list[dict[str, str]]:
    """Read the most used keys from an uncompressed Taginfo database."""
    scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    uri = database.resolve().as_uri() + "?mode=ro"  # never change the source
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        total = connection.execute("SELECT count(*) FROM keys").fetchone()[0]
        logger.info("The database contains %d keys", total)
        try:
            row = connection.execute(
                "SELECT data_until FROM source WHERE id = 'db'"
            ).fetchone()
            logger.info("OSM data until: %s", (row and row[0]) or "unknown")
        except sqlite3.Error:
            logger.warning("The database does not state the date of its data")

        # Taginfo fills in_wiki in a later build step. If no key at all is
        # marked, the column carries no information and must not be reported.
        has_wiki = connection.execute(
            "SELECT 1 FROM keys WHERE in_wiki = 1 LIMIT 1"
        ).fetchone() is not None
        if not has_wiki:
            logger.warning("in_wiki is not filled in this database; left empty")

        rows = connection.execute(KEYS_QUERY, (max_records,)).fetchall()

    records = []
    for key, *counts, in_wiki in rows:
        values = ["" if value is None else str(value) for value in counts]
        wiki = ("✔" if in_wiki else "-") if has_wiki else ""
        records.append(
            {
                "tag_key": key,
                "count_all": values[0],
                "count_nodes": values[1],
                "count_ways": values[2],
                "count_relations": values[3],
                "unique_values": values[4],
                "in_wiki": wiki,
                "scraped_at": scraped_at,
            }
        )
    return records


def export_keys(
    database_path: str | Path,
    max_records: int = 500,
    output_path: str | Path = DEFAULT_OUTPUT,
    min_records: int = 200,
) -> str:
    """Convert a downloaded Taginfo database to the CSV of the data contract.

    Args:
        database_path: ``taginfo-db.db`` or ``taginfo-db.db.bz2``.
        max_records: Number of keys to export, most used first.
        output_path: Destination CSV file (overwritten on success only).
        min_records: Fail if fewer records are available. It is lowered to
            ``max_records`` when ``max_records`` is smaller.

    Returns:
        The path of the saved CSV file as a string.

    Raises:
        Every error is logged and passed to the caller.
    """
    if max_records < 1:
        raise ValueError("max_records must be positive")

    source = Path(database_path)
    logger.info("Export started: source=%s, max_records=%d", source, max_records)
    try:
        if not source.is_file():
            raise FileNotFoundError(f"Database file not found: {source}")
        with tempfile.TemporaryDirectory() as folder:
            database = source
            if source.suffix == ".bz2":
                database = Path(folder) / "taginfo-db.db"
                logger.info("Uncompressing the database")
                with bz2.open(source, "rb") as packed, database.open("wb") as plain:
                    shutil.copyfileobj(packed, plain)
            records = read_keys(database, max_records)

        required = min(min_records, max_records)
        if len(records) < required:
            raise ScraperError(
                f"Only {len(records)} records available, at least {required} required"
            )
        saved_path = save_csv(records, output_path)
    except Exception:
        logger.exception("Status: FAILED")
        raise

    logger.info("Saved %d records to %s", len(records), saved_path.resolve())
    logger.info("Status: SUCCESS")
    return str(saved_path)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point. Returns the process exit code."""
    parser = argparse.ArgumentParser(description="Export Taginfo keys to CSV.")
    parser.add_argument("database", type=Path, help="taginfo-db.db or .db.bz2")
    parser.add_argument("--max-records", type=int, default=500)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--min-records", type=int, default=200)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    try:
        export_keys(args.database, args.max_records, args.output, args.min_records)
    except Exception:
        return 1  # details are already in the log
    return 0


if __name__ == "__main__":
    sys.exit(main())
