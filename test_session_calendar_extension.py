import csv
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"
CSV = ROOT / f"evidence/session_calendar_extension_{STAMP}.csv"
JSON = ROOT / f"evidence/session_calendar_extension_{STAMP}.json"


class SessionCalendarExtensionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with CSV.open(encoding="utf-8-sig") as f:
            cls.rows = list(csv.DictReader(f))
        cls.summary = json.loads(JSON.read_text())

    def test_all_hf_files_parsed(self):
        self.assertEqual(self.summary["hf_files"], 6429)
        self.assertEqual(self.summary["parsed"], 6429)
        self.assertEqual(self.summary["skipped"], 0)
        self.assertEqual(len(self.rows), 6429)

    def test_classification_counts(self):
        classes = Counter(r["extension_classification"] for r in self.rows)
        self.assertEqual(classes["MATCH_VERIFIED_OPEN"], 3340)
        self.assertEqual(classes["UPGRADE_CANDIDATE_PROJECT_ACCEPTED"], 236)
        self.assertEqual(classes["PRE_CALENDAR_COVERAGE"], 2845)
        self.assertEqual(classes["CALENDAR_GAP_REVIEW"], 8)
        self.assertEqual(classes["CONFLICT_INDEX_VS_CALENDAR_REVIEW"], 0)

    def test_no_conflicts_with_verified_closed(self):
        closed = {r["date"] for r in self.rows
                  if r["calendar_status"].startswith("VERIFIED")
                  and "CLOSED" in r["calendar_status"]}
        self.assertFalse(any(r["date"] in closed for r in self.rows))

    def test_pre_2012_coverage_range(self):
        pre = [r for r in self.rows
               if r["extension_classification"] == "PRE_CALENDAR_COVERAGE"]
        self.assertEqual(pre[0]["date"], "1997-07-20")
        self.assertEqual(pre[-1]["date"], "2011-11-30")

    def test_weekday_anomalies_flagged(self):
        anomalies = [r for r in self.rows
                     if r["session_plausibility"] == "NON_TRADING_WEEKDAY_ANOMALY_REVIEW"]
        self.assertEqual(len(anomalies), 36)
        self.assertTrue(all(r["hf_weekday"] in ("Fri", "Sat") for r in anomalies))

    def test_review_only_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)
        self.assertIn("Review-only", self.summary["note"])


if __name__ == "__main__":
    unittest.main()
