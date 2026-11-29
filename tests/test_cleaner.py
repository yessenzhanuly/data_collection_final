"""Tests for src/cleaner.py and src/validator.py (run with pytest or unittest)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import cleaner  # noqa: E402
import validator  # noqa: E402
from validator import DataQualityError  # noqa: E402

NNBSP = "\u202f"  # narrow no-break space: Taginfo's thousands separator
TS = "2026-11-29T13:58:11+00:00"


def make_row(key="building", all_="1 000", nodes="100", ways="800", rels="100",
             values="5", wiki="\u2714", ts=TS):
    """One raw row; spaces in numbers become U+202F."""
    f = lambda v: v.replace(" ", NNBSP)
    return {
        "tag_key": key, "count_all": f(all_), "count_nodes": f(nodes),
        "count_ways": f(ways), "count_relations": f(rels),
        "unique_values": f(values), "in_wiki": wiki, "scraped_at": ts,
    }


def make_raw(rows):
    return pd.DataFrame(rows, columns=validator.COLUMNS, dtype=str)


def many_rows(n):
    """n valid rows with different keys (sum check: 1 + 1 + 1 = 3)."""
    return [make_row(key=f"key{i}", all_="3", nodes="1", ways="1", rels="1") for i in range(n)]


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write_raw(self, rows, name="raw_data.csv"):
        path = self.dir / name
        make_raw(rows).to_csv(path, index=False, encoding="utf-8", lineterminator="\r\n")
        return path


class TestParsing(unittest.TestCase):
    def test_count_with_narrow_nbsp(self):
        self.assertEqual(validator.parse_count(f"3{NNBSP}004{NNBSP}434"), ("ok", 3004434))

    def test_count_with_other_separators(self):
        self.assertEqual(validator.parse_count("1\u00a0234"), ("ok", 1234))
        self.assertEqual(validator.parse_count(" 1 234 "), ("ok", 1234))

    def test_count_plain_and_zero(self):
        self.assertEqual(validator.parse_count("204"), ("ok", 204))
        self.assertEqual(validator.parse_count("0"), ("ok", 0))

    def test_count_missing_markers(self):
        for value in ("-", "", "  ", "\u2013"):
            self.assertEqual(validator.parse_count(value)[0], validator.MISSING, repr(value))

    def test_count_invalid(self):
        for value in ("abc", "12.5", "1e6", "12a"):
            self.assertEqual(validator.parse_count(value)[0], validator.INVALID, repr(value))

    def test_count_negative_is_parsed(self):
        self.assertEqual(validator.parse_count("-5"), ("ok", -5))

    def test_in_wiki(self):
        self.assertEqual(validator.parse_in_wiki("\u2714"), ("ok", 1))
        self.assertEqual(validator.parse_in_wiki("-"), ("ok", 0))
        self.assertEqual(validator.parse_in_wiki(""), (validator.MISSING, None))
        self.assertEqual(validator.parse_in_wiki("yes")[0], validator.INVALID)

    def test_scraped_at_normalised_to_utc(self):
        self.assertEqual(validator.parse_scraped_at(TS), ("ok", TS))
        self.assertEqual(
            validator.parse_scraped_at("2026-11-29T18:58:11+05:00"), ("ok", TS)
        )
        self.assertEqual(validator.parse_scraped_at("2026-11-29T13:58:11Z"), ("ok", TS))
        self.assertEqual(validator.parse_scraped_at("2026-11-29 13:58:11"), ("ok", TS))

    def test_scraped_at_bad(self):
        self.assertEqual(validator.parse_scraped_at("29/11/2026")[0], validator.INVALID)
        self.assertEqual(validator.parse_scraped_at("")[0], validator.MISSING)


class TestCleanDataFrame(unittest.TestCase):
    def clean(self, rows):
        return cleaner.clean_dataframe(make_raw(rows))

    def test_numbers_become_integers(self):
        cleaned, _, _ = self.clean([make_row(all_="1 001 000", nodes="1 000", ways="1 000 000", rels="0")])
        self.assertEqual(cleaned.loc[0, "count_all"], 1001000)
        for col in validator.INTEGER_COLUMNS:
            self.assertTrue(pd.api.types.is_integer_dtype(cleaned[col]), col)

    def test_wiki_converted_and_unknown_kept(self):
        rows = [make_row(key="a", wiki="\u2714"), make_row(key="b", wiki="-"), make_row(key="c", wiki="")]
        cleaned, rejected, steps = self.clean(rows)
        self.assertEqual(cleaned["in_wiki"].tolist(), [1, 0, pd.NA])
        self.assertEqual(len(rejected), 0)
        self.assertEqual(steps["in_wiki_unknown_kept_as_null"], 1)

    def test_duplicates_removed_keep_first(self):
        rows = [make_row(key="a", values="1"), make_row(key="a", values="2"), make_row(key="b")]
        cleaned, rejected, steps = self.clean(rows)
        self.assertEqual(cleaned["tag_key"].tolist(), ["a", "b"])
        self.assertEqual(cleaned.loc[0, "unique_values"], 1)  # first occurrence kept
        self.assertEqual(steps["rows_removed_by_reason"]["duplicate_tag_key"], 1)
        self.assertEqual(rejected["reason"].tolist(), ["duplicate_tag_key"])

    def test_keys_differing_only_by_case_are_not_duplicates(self):
        cleaned, _, _ = self.clean([make_row(key="Name"), make_row(key="name")])
        self.assertEqual(cleaned["tag_key"].tolist(), ["Name", "name"])

    def test_key_spelling_is_preserved(self):
        keys = ["addr:Street", "name:ru", "a b", " lead", "trail ", "NA", "null", "кириллица"]
        cleaned, _, _ = self.clean([make_row(key=k) for k in keys])
        self.assertEqual(cleaned["tag_key"].tolist(), keys)

    def test_invisible_characters_removed_from_key(self):
        cleaned, _, steps = self.clean([make_row(key="build\u200bing\r\n")])
        self.assertEqual(cleaned.loc[0, "tag_key"], "building")
        self.assertEqual(steps["tag_keys_with_control_characters_removed"], 1)

    def test_empty_key_rejected(self):
        cleaned, rejected, _ = self.clean([make_row(key="\u200b"), make_row(key="ok")])
        self.assertEqual(cleaned["tag_key"].tolist(), ["ok"])
        self.assertEqual(rejected["reason"].tolist(), ["empty_tag_key"])

    def test_missing_counts_rejected(self):
        rows = [make_row(key="a", nodes="-"), make_row(key="b", values=""), make_row(key="c")]
        cleaned, rejected, _ = self.clean(rows)
        self.assertEqual(cleaned["tag_key"].tolist(), ["c"])
        self.assertEqual(set(rejected["reason"]), {"missing_required_value"})

    def test_invalid_types_rejected(self):
        rows = [make_row(key="a", ways="many"), make_row(key="b", wiki="maybe"),
                make_row(key="c", ts="yesterday"), make_row(key="d")]
        cleaned, rejected, _ = self.clean(rows)
        self.assertEqual(cleaned["tag_key"].tolist(), ["d"])
        self.assertEqual(rejected["reason"].tolist(), ["invalid_data_type"] * 3)

    def test_negative_values_rejected(self):
        cleaned, rejected, _ = self.clean(
            [make_row(key="a", all_="0", nodes="-5", ways="5", rels="0"), make_row(key="b")]
        )
        self.assertEqual(cleaned["tag_key"].tolist(), ["b"])
        self.assertEqual(rejected["reason"].tolist(), ["negative_value"])

    def test_count_mismatch_is_rejected_not_fixed(self):
        cleaned, rejected, _ = self.clean(
            [make_row(key="a", all_="1 000", nodes="100", ways="800", rels="99"), make_row(key="b")]
        )
        self.assertEqual(cleaned["tag_key"].tolist(), ["b"])
        self.assertEqual(rejected["reason"].tolist(), ["count_all_mismatch"])
        # the original values of the rejected row are kept for investigation
        self.assertEqual(rejected.loc[0, "count_relations"], "99")

    def test_every_cleaned_row_satisfies_sum_rule(self):
        cleaned, _, _ = self.clean(many_rows(5))
        total = cleaned["count_nodes"] + cleaned["count_ways"] + cleaned["count_relations"]
        self.assertTrue((total == cleaned["count_all"]).all())

    def test_column_order_is_kept(self):
        cleaned, _, _ = self.clean([make_row()])
        self.assertEqual(list(cleaned.columns), validator.COLUMNS)

    def test_wrong_columns_raise(self):
        with self.assertRaises(DataQualityError):
            cleaner.clean_dataframe(pd.DataFrame({"x": ["1"]}))

    def test_input_dataframe_not_modified(self):
        raw = make_raw([make_row(key="a"), make_row(key="a")])
        snapshot = raw.copy()
        cleaner.clean_dataframe(raw)
        pd.testing.assert_frame_equal(raw, snapshot)


class TestCleanData(TempDirCase):
    def paths(self):
        return dict(
            output_path=self.dir / "cleaned_data.csv",
            report_path=self.dir / "quality_report.json",
            rejected_path=self.dir / "rejected_rows.csv",
        )

    def test_literal_na_and_null_keys_survive_reading(self):
        path = self.write_raw([make_row(key="NA"), make_row(key="null"), make_row(key="None")])
        raw = cleaner.read_raw(path)
        self.assertEqual(raw["tag_key"].tolist(), ["NA", "null", "None"])

    def test_missing_input_file(self):
        with self.assertRaises(FileNotFoundError):
            cleaner.read_raw(self.dir / "nope.csv")

    def test_end_to_end_success(self):
        rows = many_rows(210) + [make_row(key="key0"), make_row(key="bad", nodes="x")]
        inp = self.write_raw(rows)
        original = inp.read_bytes()
        result = cleaner.clean_data(inp, **self.paths())
        self.assertEqual(result, str(self.dir / "cleaned_data.csv"))
        self.assertEqual(inp.read_bytes(), original, "raw_data.csv must not change")

        out = pd.read_csv(result, dtype=str, keep_default_na=False)
        self.assertEqual(list(out.columns), validator.COLUMNS)
        self.assertEqual(len(out), 210)
        self.assertFalse(out["tag_key"].duplicated().any())

        report = json.loads((self.dir / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "SUCCESS")
        self.assertEqual(report["before"]["records"], 212)
        self.assertEqual(report["before"]["duplicates"], 1)
        self.assertEqual(report["before"]["invalid_data_types"], 1)
        self.assertEqual(report["after"]["records"], 210)
        for metric in ("duplicates", "invalid_numeric_values",
                       "missing_required_values", "invalid_data_types"):
            self.assertEqual(report["summary"][metric]["after"], 0, metric)
        rejected = pd.read_csv(self.dir / "rejected_rows.csv", dtype=str, keep_default_na=False)
        self.assertEqual(sorted(rejected["reason"]), ["duplicate_tag_key", "invalid_data_type"])

    def test_cleaned_csv_format(self):
        inp = self.write_raw(many_rows(200) + [make_row(key="w?", wiki="")])
        cleaner.clean_data(inp, **self.paths())
        data = (self.dir / "cleaned_data.csv").read_bytes()
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "no BOM")
        self.assertNotIn(NNBSP.encode(), data)
        text = data.decode("utf-8")
        self.assertEqual(text.splitlines()[0], ",".join(validator.COLUMNS))
        self.assertIn("w?,1000,100,800,100,5,,", text)  # unknown in_wiki -> empty cell

    def test_below_threshold_raises_and_writes_nothing(self):
        inp = self.write_raw(many_rows(199))
        paths = self.paths()
        with self.assertRaises(DataQualityError):
            cleaner.clean_data(inp, **paths)
        self.assertFalse(paths["output_path"].exists())
        report = json.loads(paths["report_path"].read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "FAILED")
        self.assertIn("199", report["error"])

    def test_threshold_counts_rows_after_cleaning(self):
        # 250 rows, but 100 of them are duplicates -> only 150 valid remain
        rows = many_rows(150) + many_rows(100)
        inp = self.write_raw(rows)
        with self.assertRaises(DataQualityError):
            cleaner.clean_data(inp, **self.paths())

    def test_exactly_threshold_passes(self):
        inp = self.write_raw(many_rows(200))
        cleaner.clean_data(inp, **self.paths())
        self.assertEqual(len(pd.read_csv(self.dir / "cleaned_data.csv")), 200)

    def test_failed_run_keeps_previous_output(self):
        paths = self.paths()
        paths["output_path"].write_text("previous version", encoding="utf-8")
        inp = self.write_raw(many_rows(10))
        with self.assertRaises(DataQualityError):
            cleaner.clean_data(inp, **paths)
        self.assertEqual(paths["output_path"].read_text(encoding="utf-8"), "previous version")

    def test_custom_min_records(self):
        inp = self.write_raw(many_rows(10))
        cleaner.clean_data(inp, min_records=5, **self.paths())
        self.assertTrue((self.dir / "cleaned_data.csv").exists())

    def test_cli_exit_codes(self):
        inp = self.write_raw(many_rows(210))
        args = ["--input", str(inp), "--output", str(self.dir / "c.csv"),
                "--report", str(self.dir / "r.json"), "--rejected", str(self.dir / "x.csv")]
        self.assertEqual(cleaner.main(args), 0)
        small = self.write_raw(many_rows(3), name="small.csv")
        args[1] = str(small)
        self.assertEqual(cleaner.main(args), 1)


class TestValidator(TempDirCase):
    def cleaned(self, n=3):
        df, _, _ = cleaner.clean_dataframe(make_raw(many_rows(n)))
        return df

    def test_clean_table_has_zero_problems(self):
        metrics = validator.validate_cleaned(self.cleaned(250))
        validator.assert_valid(metrics)  # must not raise
        self.assertEqual(metrics["records"], 250)

    def test_detects_duplicates(self):
        df = self.cleaned(250)
        df.loc[1, "tag_key"] = df.loc[0, "tag_key"]
        self.assertEqual(validator.validate_cleaned(df)["duplicates"], 1)

    def test_detects_negative_and_mismatch(self):
        df = self.cleaned(250)
        df.loc[0, "count_nodes"] = -1
        df.loc[1, "count_all"] = 99
        metrics = validator.validate_cleaned(df)
        self.assertEqual(metrics["invalid_numeric_details"]["negative_values"], 1)
        self.assertGreaterEqual(metrics["invalid_numeric_details"]["count_all_mismatch_rows"], 1)
        with self.assertRaises(DataQualityError):
            validator.assert_valid(metrics)

    def test_detects_missing_required(self):
        df = self.cleaned(250)
        df.loc[0, "count_ways"] = pd.NA
        metrics = validator.validate_cleaned(df)
        self.assertEqual(metrics["missing_required_by_column"]["count_ways"], 1)
        with self.assertRaises(DataQualityError):
            validator.assert_valid(metrics)

    def test_unknown_in_wiki_is_allowed(self):
        df = self.cleaned(250)
        df["in_wiki"] = pd.array([pd.NA] * len(df), dtype="Int64")
        metrics = validator.validate_cleaned(df)
        validator.assert_valid(metrics)
        self.assertEqual(metrics["unknown_in_wiki"], 250)

    def test_detects_wrong_types_and_bad_wiki_value(self):
        df = self.cleaned(250)
        df["count_all"] = df["count_all"].astype(str)
        df.loc[0, "in_wiki"] = 7
        metrics = validator.validate_cleaned(df)
        self.assertGreaterEqual(metrics["invalid_data_types_by_column"]["count_all"], 1)
        self.assertEqual(metrics["invalid_data_types_by_column"]["in_wiki"], 1)

    def test_detects_bad_date(self):
        df = self.cleaned(250)
        df.loc[0, "scraped_at"] = "not a date"
        self.assertEqual(validator.validate_cleaned(df)["invalid_data_types_by_column"]["scraped_at"], 1)

    def test_too_few_records(self):
        metrics = validator.validate_cleaned(self.cleaned(199))
        self.assertFalse(metrics["meets_min_records"])
        with self.assertRaises(DataQualityError):
            validator.assert_valid(metrics)

    def test_wrong_columns(self):
        with self.assertRaises(DataQualityError):
            validator.validate_cleaned(pd.DataFrame({"a": [1]}))

    def test_raw_metrics_count_dirty_cells(self):
        rows = [
            make_row(key="a"),
            make_row(key="a"),                                   # duplicate
            make_row(key="b", nodes="-"),                        # missing
            make_row(key="c", ways="zzz"),                       # invalid type
            make_row(key="d", all_="0", nodes="-4", ways="4", rels="0"),  # negative (sum is still 0)
            make_row(key="e", all_="10", nodes="1", ways="1", rels="1"),  # mismatch
        ]
        m = validator.raw_quality_metrics(make_raw(rows))
        self.assertEqual(m["records"], 6)
        self.assertEqual(m["duplicates"], 1)
        self.assertEqual(m["missing_required_values"], 1)
        self.assertEqual(m["invalid_data_types"], 1)
        self.assertEqual(m["invalid_numeric_details"]["negative_values"], 1)
        self.assertEqual(m["invalid_numeric_details"]["count_all_mismatch_rows"], 1)

    def test_validate_cleaned_csv_roundtrip_with_null(self):
        df = self.cleaned(205)
        df.loc[0, "in_wiki"] = pd.NA
        path = self.dir / "c.csv"
        cleaner.write_csv(df, path)
        metrics = validator.validate_cleaned_csv(path)
        self.assertEqual(metrics["records"], 205)
        self.assertEqual(metrics["unknown_in_wiki"], 1)

    def test_validate_cleaned_csv_raises_when_dirty(self):
        path = self.dir / "c.csv"
        df = self.cleaned(205)
        df.loc[1, "tag_key"] = df.loc[0, "tag_key"]
        cleaner.write_csv(df, path)
        with self.assertRaises(DataQualityError):
            validator.validate_cleaned_csv(path)
        # but the metrics can still be obtained without raising
        metrics = validator.validate_cleaned_csv(path, raise_on_error=False)
        self.assertEqual(metrics["duplicates"], 1)


RAW_PATH = PROJECT_ROOT / "data" / "raw_data.csv"


@unittest.skipUnless(RAW_PATH.is_file(), "data/raw_data.csv not found")
class TestRealData(TempDirCase):
    def test_real_dataset_meets_readiness_criterion(self):
        out = cleaner.clean_data(
            RAW_PATH, self.dir / "c.csv", self.dir / "r.json", self.dir / "x.csv"
        )
        df = validator.load_cleaned_csv(out)
        self.assertGreaterEqual(len(df), 200)
        self.assertEqual(df["tag_key"].duplicated().sum(), 0)
        metrics = validator.validate_cleaned(df)
        validator.assert_valid(metrics)
        # first row of the real Taginfo table
        self.assertEqual(df.loc[0, "tag_key"], "building")
        self.assertIsInstance(int(df.loc[0, "count_all"]), int)

    def test_real_keys_are_unchanged(self):
        raw = cleaner.read_raw(RAW_PATH)
        cleaned, _, _ = cleaner.clean_dataframe(raw)
        self.assertEqual(set(cleaned["tag_key"]), set(raw["tag_key"]))


if __name__ == "__main__":
    unittest.main()
