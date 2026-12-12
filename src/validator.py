from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

COLUMNS = [
    "tag_key",
    "count_all",
    "count_nodes",
    "count_ways",
    "count_relations",
    "unique_values",
    "in_wiki",
    "scraped_at",
]
COUNT_COLUMNS = ["count_all", "count_nodes", "count_ways", "count_relations"]
INTEGER_COLUMNS = COUNT_COLUMNS + ["unique_values"]
REQUIRED_COLUMNS = ["tag_key"] + INTEGER_COLUMNS + ["scraped_at"]

MIN_RECORDS = 200

WIKI_YES = "\u2714"
_SEPARATORS = "\u202f\u00a0\u2009\u2007 '\u2019,"
_SEPARATORS_RE = re.compile(f"[{re.escape(_SEPARATORS)}]")
_INVISIBLE_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\r\n\t\x00-\x1f\x7f]")
_INT_RE = re.compile(r"-?\d+")
MISSING_MARKERS = {"", "-", "\u2013", "\u2014"}

MISSING = "missing"
INVALID = "invalid"


class DataQualityError(ValueError):
    pass


def normalize_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    text = _INVISIBLE_RE.sub("", text)
    return text.strip(_SEPARATORS)


def parse_count(value: Any) -> tuple[str, int | None]:
    text = normalize_cell(value)
    if text in MISSING_MARKERS:
        return MISSING, None
    text = _SEPARATORS_RE.sub("", text)
    if _INT_RE.fullmatch(text):
        return "ok", int(text)
    return INVALID, None


def parse_in_wiki(value: Any) -> tuple[str, int | None]:
    text = normalize_cell(value)
    if text == "":
        return MISSING, None
    if text == WIKI_YES:
        return "ok", 1
    if text in {"-", "\u2013", "\u2014"}:
        return "ok", 0
    if text in {"0", "1"}:
        return "ok", int(text)
    return INVALID, None


def parse_scraped_at(value: Any) -> tuple[str, str | None]:
    text = normalize_cell(value)
    if text == "":
        return MISSING, None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return INVALID, None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return "ok", parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _check_columns(df: pd.DataFrame) -> None:
    if list(df.columns) != COLUMNS:
        raise DataQualityError(
            f"Unexpected columns {list(df.columns)}; expected {COLUMNS}"
        )


def raw_quality_metrics(raw: pd.DataFrame) -> dict[str, Any]:
    _check_columns(raw)
    missing_by_column = {c: 0 for c in REQUIRED_COLUMNS}
    invalid_by_column = {c: 0 for c in COLUMNS}
    negatives = 0
    mismatches = 0
    unknown_wiki = 0

    for row in raw.to_dict("records"):
        parsed: dict[str, int | None] = {}
        for col in INTEGER_COLUMNS:
            status, number = parse_count(row[col])
            if status == MISSING:
                missing_by_column[col] += 1
            elif status == INVALID:
                invalid_by_column[col] += 1
            else:
                parsed[col] = number
                if number is not None and number < 0:
                    negatives += 1
        if all(c in parsed for c in COUNT_COLUMNS):
            total = parsed["count_nodes"] + parsed["count_ways"] + parsed["count_relations"]
            if total != parsed["count_all"]:
                mismatches += 1

        if normalize_cell_key(row["tag_key"]) == "":
            missing_by_column["tag_key"] += 1
        status, _ = parse_scraped_at(row["scraped_at"])
        if status == MISSING:
            missing_by_column["scraped_at"] += 1
        elif status == INVALID:
            invalid_by_column["scraped_at"] += 1
        status, _ = parse_in_wiki(row["in_wiki"])
        if status == MISSING:
            unknown_wiki += 1
        elif status == INVALID:
            invalid_by_column["in_wiki"] += 1

    return {
        "records": int(len(raw)),
        "duplicates": int(raw["tag_key"].duplicated().sum()),
        "invalid_numeric_values": negatives + mismatches,
        "invalid_numeric_details": {
            "negative_values": negatives,
            "count_all_mismatch_rows": mismatches,
        },
        "missing_required_values": sum(missing_by_column.values()),
        "missing_required_by_column": missing_by_column,
        "invalid_data_types": sum(invalid_by_column.values()),
        "invalid_data_types_by_column": invalid_by_column,
        "unknown_in_wiki": unknown_wiki,
    }


def normalize_cell_key(value: Any) -> str:
    text = "" if value is None else str(value)
    return _INVISIBLE_RE.sub("", text).strip()


def validate_cleaned(df: pd.DataFrame, min_records: int = MIN_RECORDS) -> dict[str, Any]:
    _check_columns(df)

    invalid_types = 0
    invalid_types_by_column: dict[str, int] = {}

    def _bad(column: str, count: int) -> None:
        nonlocal invalid_types
        if count:
            invalid_types += count
            invalid_types_by_column[column] = invalid_types_by_column.get(column, 0) + count

    for col in INTEGER_COLUMNS + ["in_wiki"]:
        if not pd.api.types.is_integer_dtype(df[col]):
            _bad(col, int(df[col].notna().sum()))
    if pd.api.types.is_integer_dtype(df["in_wiki"]):
        _bad("in_wiki", int((~df["in_wiki"].dropna().isin([0, 1])).sum()))
    for text_col in ("tag_key", "scraped_at"):
        if not (
            pd.api.types.is_string_dtype(df[text_col])
            or pd.api.types.is_object_dtype(df[text_col])
        ):
            _bad(text_col, int(df[text_col].notna().sum()))
    date_status = df["scraped_at"].map(lambda v: parse_scraped_at(v)[0])
    _bad("scraped_at", int((date_status == INVALID).sum()))

    numeric_ok = all(pd.api.types.is_integer_dtype(df[c]) for c in INTEGER_COLUMNS)
    negatives = 0
    mismatches = 0
    if numeric_ok:
        negatives = int(sum((df[c].dropna() < 0).sum() for c in INTEGER_COLUMNS))
        total = df["count_nodes"] + df["count_ways"] + df["count_relations"]
        mismatches = int(((total != df["count_all"]) & total.notna() & df["count_all"].notna()).sum())

    missing_by_column = {}
    for col in REQUIRED_COLUMNS:
        series = df[col]
        n_missing = int(series.isna().sum())
        if col in ("tag_key", "scraped_at"):
            n_missing += int(series.dropna().map(lambda v: normalize_cell_key(v) == "").sum())
        missing_by_column[col] = n_missing

    return {
        "records": int(len(df)),
        "duplicates": int(df["tag_key"].duplicated().sum()),
        "invalid_numeric_values": negatives + mismatches,
        "invalid_numeric_details": {
            "negative_values": negatives,
            "count_all_mismatch_rows": mismatches,
        },
        "missing_required_values": sum(missing_by_column.values()),
        "missing_required_by_column": missing_by_column,
        "invalid_data_types": invalid_types,
        "invalid_data_types_by_column": invalid_types_by_column,
        "unknown_in_wiki": int(df["in_wiki"].isna().sum()),
        "meets_min_records": bool(len(df) >= min_records),
    }


def assert_valid(metrics: dict[str, Any], min_records: int = MIN_RECORDS) -> None:
    problems = []
    if metrics["records"] < min_records:
        problems.append(f"only {metrics['records']} records, need at least {min_records}")
    for key in ("duplicates", "invalid_numeric_values", "missing_required_values", "invalid_data_types"):
        if metrics[key]:
            problems.append(f"{key} = {metrics[key]} (expected 0)")
    if problems:
        raise DataQualityError("Cleaned data failed validation: " + "; ".join(problems))


def load_cleaned_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        encoding="utf-8",
        dtype={c: "Int64" for c in INTEGER_COLUMNS + ["in_wiki"]}
        | {"tag_key": str, "scraped_at": str},
        keep_default_na=False,
        na_values={"in_wiki": [""]},
    )
    return df


def validate_cleaned_csv(
    path: str | Path, min_records: int = MIN_RECORDS, raise_on_error: bool = True
) -> dict[str, Any]:
    df = load_cleaned_csv(path)
    metrics = validate_cleaned(df, min_records=min_records)
    if raise_on_error:
        assert_valid(metrics, min_records=min_records)
    logger.info("Validation of %s passed: %d records", path, metrics["records"])
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a cleaned Taginfo CSV file.")
    parser.add_argument("path", nargs="?", default=str(PROJECT_ROOT / "data" / "cleaned_data.csv"))
    parser.add_argument("--min-records", type=int, default=MIN_RECORDS)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        metrics = validate_cleaned_csv(args.path, min_records=args.min_records)
    except DataQualityError as exc:
        logger.error("%s", exc)
        return 1
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
