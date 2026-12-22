"""Regression tests for the Kaggle floorsheet gap-fill evidence."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class KaggleFloorsheetGapfillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads(
            (ROOT / "evidence" / "pre2024_kaggle_floorsheet_2026-11-29.json")
            .read_text())
        with (ROOT / "evidence" /
              "pre2024_kaggle_floorsheet_2026-11-29.csv").open() as f:
            cls.rows = list(csv.DictReader(f))

    def test_summary_counts(self):
        s = self.summary
        self.assertEqual(s["input_keys"], 1436)
        self.assertEqual(s["keys_with_floorsheet_trades"], 815)
        self.assertEqual(s["keys_no_floorsheet_trades"], 221)
        self.assertEqual(s["floorsheet_files_available"], 720)
        self.assertEqual(s["admitted_records"], 0)

    def test_all_output_dates_within_coverage(self):
        for r in self.rows:
            self.assertGreaterEqual(r["trade_date"], "2014-05-05")

    def test_derived_ohlcv_geometry(self):
        for r in self.rows:
            if r["kaggle_class"] != "FLOORSHEET_SYMBOL_PRESENT":
                continue
            self.assertLessEqual(float(r["fs_low"]), float(r["fs_high"]))
            self.assertLessEqual(int(r["fs_n_trades"]), int(r["fs_volume"]))


class Fail72KaggleFloorsheetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads(
            (ROOT / "evidence" / "fail72_kaggle_floorsheet_2026-11-29.json")
            .read_text())

    def test_classes(self):
        c = self.summary["classes"]
        self.assertEqual(c.get("OPEN_ARTIFACT_FS_CORROBORATES_HLC"), 9)
        self.assertEqual(c.get("MULTI_FIELD_OUT_OF_RANGE_REVIEW"), 5)
        self.assertEqual(sum(c.values()), 20)
        self.assertEqual(self.summary["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()


class ChukulNonSessionAdjudicationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(
            (ROOT / "evidence" /
             "chukul_non_session_date_adjudication_2026-11-29.json")
            .read_text())

    def test_split(self):
        self.assertEqual(self.d["chukul_not_in_calendar_rows"], 614)
        self.assertEqual(len(self.d["real_session_candidates"]), 5)
        self.assertEqual(len(self.d["phantom_duplicate_dates"]), 5)
        self.assertEqual(self.d["phantom_rows"], 387)
        self.assertEqual(self.d["admitted_records"], 0)


class KaggleScrapeGapsTest(unittest.TestCase):
    def test_scrape_gaps(self):
        d = json.loads(
            (ROOT / "evidence" /
             "kaggle_floorsheet_scrape_gaps_2026-11-29.json").read_text())
        self.assertEqual(d["post_coverage_dates_without_file"], 32)
        self.assertTrue(d["all_verified_open"])
        self.assertTrue(all(v > 0 for v in d["zeuton_rows_per_date"].values()))


class CalendarGapFinalTest(unittest.TestCase):
    def test_adjudication(self):
        d = json.loads(
            (ROOT / "evidence" /
             "calendar_gap_final_adjudication_2026-11-29.json").read_text())
        self.assertEqual(len(d["real_missing_sessions"]), 5)
        self.assertEqual(len(d["phantom_chukul_dates"]), 5)
        self.assertEqual(d["phantom_rows"], 387)
        self.assertEqual(d["admitted_records"], 0)


class Fail72FinalTest(unittest.TestCase):
    def test_unresolved(self):
        d = json.loads(
            (ROOT / "evidence" /
             "fail72_final_unresolved_2026-11-29.json").read_text())
        self.assertEqual(d["unresolved_count"], 11)
        self.assertEqual(d["admitted_records"], 0)


class LedgerAnomalyRepairTest(unittest.TestCase):
    def test_repair_candidates(self):
        d = json.loads(
            (ROOT / "evidence" /
             "ledger_anomaly_repair_candidates_2026-11-29.json").read_text())
        self.assertEqual(sum(d["fields_differing_histogram"].values()), 21)
        self.assertEqual(d["admitted_records"], 0)
