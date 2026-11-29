"""Cleaning of data/raw_data.csv: writes cleaned_data.csv, quality_report.json and rejected_rows.csv.

raw_data.csv is never modified and OSM keys are kept as scraped.

Import (Airflow):  from cleaner import clean_data
Standalone use:    python src/cleaner.py --help
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from validator import (
    COLUMNS,
    INTEGER_COLUMNS,
    INVALID,
    MIN_RECORDS,
    MISSING,
    DataQualityError,
    _INVISIBLE_RE,
    parse_count,
    parse_in_wiki,
    parse_scraped_at,
    raw_quality_metrics,
    validate_cleaned,
    validate_cleaned_csv,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "raw_data.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "cleaned_data.csv"
DEFAULT_REPORT = PROJECT_ROOT / "data" / "quality_report.json"
DEFAULT_REJECTED = PROJECT_ROOT / "data" / "rejected_rows.csv"

# a rejected row is counted once, under the first reason that applies
REASONS = (
    "empty_tag_key",
    "duplicate_tag_key",
    "missing_required_value",
    "invalid_data_type",
    "negative_value",
    "count_all_mismatch",
)


def read_raw(path: str | Path) -> pd.DataFrame:
    """Read raw_data.csv as strings (keys like NA or null must not become NaN)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Raw data file not found: {path}")
    # utf-8-sig so a BOM would not break the first column name
    raw = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    if list(raw.columns) != COLUMNS:
        raise DataQualityError(f"Unexpected columns {list(raw.columns)}; expected {COLUMNS}")
    return raw


def clean_tag_key(value: Any) -> str:
    """Drop control and zero-width characters from a key; spaces and case stay."""
    return _INVISIBLE_RE.sub("", "" if value is None else str(value))


def clean_dataframe(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Return (cleaned, rejected, steps) for a raw all-string table."""
    if list(raw.columns) != COLUMNS:
        raise DataQualityError(f"Unexpected columns {list(raw.columns)}; expected {COLUMNS}")

    kept: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    reasons: Counter[str] = Counter()
    separators_removed = 0
    keys_modified = 0
    wiki_unknown = 0

    def reject(row: dict[str, Any], reason: str) -> None:
        reasons[reason] += 1
        rejected.append({**row, "reason": reason})

    for row in raw.to_dict("records"):
        key = clean_tag_key(row["tag_key"])
        if key != row["tag_key"]:
            keys_modified += 1
        if key.strip() == "":
            reject(row, "empty_tag_key")
            continue
        if key in seen_keys:  # exact, case-sensitive comparison
            reject(row, "duplicate_tag_key")
            continue

        record: dict[str, Any] = {"tag_key": key}
        problem: str | None = None

        for col in INTEGER_COLUMNS:
            status, number = parse_count(row[col])
            if status == MISSING:
                problem = problem or "missing_required_value"
            elif status == INVALID:
                problem = "invalid_data_type"
            else:
                if any(ch in str(row[col]) for ch in "\u202f\u00a0\u2009\u2007 "):
                    separators_removed += 1
                record[col] = number
        status, wiki = parse_in_wiki(row["in_wiki"])
        if status == INVALID:
            problem = "invalid_data_type"
        record["in_wiki"] = wiki  # None = unknown
        status, stamp = parse_scraped_at(row["scraped_at"])
        if status == MISSING:
            problem = problem or "missing_required_value"
        elif status == INVALID:
            problem = "invalid_data_type"
        record["scraped_at"] = stamp

        if problem is None:
            if any(record[c] < 0 for c in INTEGER_COLUMNS):
                problem = "negative_value"
            elif record["count_all"] != (
                record["count_nodes"] + record["count_ways"] + record["count_relations"]
            ):
                # no way to tell which of the four numbers is wrong, so reject
                problem = "count_all_mismatch"
        if problem is not None:
            reject(row, problem)
            continue

        seen_keys.add(key)
        if record["in_wiki"] is None:
            wiki_unknown += 1
        kept.append(record)

    cleaned = pd.DataFrame(kept, columns=COLUMNS)
    for col in INTEGER_COLUMNS + ["in_wiki"]:
        cleaned[col] = cleaned[col].astype("Int64")
    cleaned["tag_key"] = cleaned["tag_key"].astype(str)
    cleaned["scraped_at"] = cleaned["scraped_at"].astype(str)

    rejected_df = pd.DataFrame(rejected, columns=COLUMNS + ["reason"])
    steps = {
        "rows_read": int(len(raw)),
        "rows_kept": int(len(cleaned)),
        "rows_removed": int(len(rejected_df)),
        "rows_removed_by_reason": {r: int(reasons.get(r, 0)) for r in REASONS},
        "tag_keys_with_control_characters_removed": keys_modified,
        "numeric_cells_with_separators_cleaned": separators_removed,
        "in_wiki_unknown_kept_as_null": wiki_unknown,
    }
    return cleaned, rejected_df, steps


def _atomic_write(path: Path, writer) -> None:
    """Write to a temp file, then replace the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    os.close(fd)
    try:
        writer(Path(tmp_name))
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)


def write_csv(df: pd.DataFrame, path: str | Path) -> None:
    """UTF-8 CSV without BOM; NULL is written as an empty cell."""
    _atomic_write(
        Path(path),
        lambda tmp: df.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n"),
    )


def write_json(data: dict[str, Any], path: str | Path) -> None:
    _atomic_write(
        Path(path),
        lambda tmp: tmp.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        ),
    )


def _summary_table(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, int]]:
    """The five report metrics, before and after."""
    names = {
        "records": "records",
        "duplicates": "duplicates",
        "invalid_numeric_values": "invalid_numeric_values",
        "missing_required_values": "missing_required_values",
        "invalid_data_types": "invalid_data_types",
    }
    return {n: {"before": before[k], "after": after[k]} for n, k in names.items()}


def clean_data(
    input_path: str | Path = DEFAULT_INPUT,
    output_path: str | Path = DEFAULT_OUTPUT,
    report_path: str | Path | None = DEFAULT_REPORT,
    rejected_path: str | Path | None = DEFAULT_REJECTED,
    min_records: int = MIN_RECORDS,
) -> str:
    """Clean input_path into output_path and return the output path.

    Raises DataQualityError if fewer than min_records rows are left or the
    result fails validation; output_path is not written in that case.
    The report is written either way.
    """
    input_path, output_path = Path(input_path), Path(output_path)
    logger.info("Reading %s", input_path)
    raw = read_raw(input_path)
    before = raw_quality_metrics(raw)
    logger.info(
        "Raw data: %d records, %d duplicates, %d missing, %d invalid numbers, %d invalid types",
        before["records"],
        before["duplicates"],
        before["missing_required_values"],
        before["invalid_numeric_values"],
        before["invalid_data_types"],
    )

    cleaned, rejected, steps = clean_dataframe(raw)
    logger.info(
        "Cleaning: kept %d, removed %d %s",
        steps["rows_kept"],
        steps["rows_removed"],
        {k: v for k, v in steps["rows_removed_by_reason"].items() if v},
    )
    if rejected_path is not None:
        write_csv(rejected, rejected_path)

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        "input_file": input_path.name,
        "output_file": output_path.name,
        "min_records_required": min_records,
        "status": "FAILED",
        "cleaning_steps": steps,
        "before": before,
    }

    try:
        if len(cleaned) < min_records:
            raise DataQualityError(
                f"Only {len(cleaned)} valid records remain after cleaning; "
                f"at least {min_records} are required. Output not written."
            )
        # validate the temp file before it replaces the real output
        def _write_and_validate(tmp: Path) -> None:
            cleaned.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
            metrics = validate_cleaned_csv(tmp, min_records=min_records)
            report["after"] = metrics

        _atomic_write(output_path, _write_and_validate)
        report["status"] = "SUCCESS"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        if "after" not in report:
            report["after"] = validate_cleaned(cleaned, min_records=min_records)
        logger.error("Cleaning failed: %s", exc)
        raise
    finally:
        if report_path is not None:
            if "after" in report:
                report["summary"] = _summary_table(before, report["after"])
            write_json(report, report_path)
            logger.info("Quality report written to %s", report_path)

    logger.info("Cleaned data written to %s (%d records)", output_path, len(cleaned))
    return str(output_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clean data/raw_data.csv (Taginfo Kazakhstan).")
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--rejected", default=str(DEFAULT_REJECTED))
    parser.add_argument("--min-records", type=int, default=MIN_RECORDS)
    parser.add_argument("--log-file", default=None)
    args = parser.parse_args(argv)

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if args.log_file:
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    try:
        out = clean_data(args.input, args.output, args.report, args.rejected, args.min_records)
    except Exception as exc:
        logger.error("Status: FAILED (%s)", exc)
        return 1
    logger.info("Status: SUCCESS -> %s", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
