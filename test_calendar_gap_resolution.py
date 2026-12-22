import csv
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"


class CalendarGapResolutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corr_path = ROOT / f"evidence/gap_upgrade_chukul_corroboration_{STAMP}.csv"
        with cls.corr_path.open(encoding="utf-8-sig") as f:
            cls.corr = list(csv.DictReader(f))
        cls.corr_sum = json.loads(
            (ROOT / f"evidence/gap_upgrade_chukul_corroboration_{STAMP}.json").read_text())
        cls.gapfill = json.loads(
            (ROOT / f"evidence/hf_floorsheet_gap_fill_yonepse_{STAMP}.json").read_text())
        cls.tail = json.loads(
            (ROOT / f"evidence/floorsheet_tail_extension_yonepse_{STAMP}.json").read_text())
        cls.coverage = json.loads(
            (ROOT / f"evidence/hf_floorsheet_coverage_{STAMP}.json").read_text())
        cls.holiday = json.loads(
            (ROOT / f"evidence/post_2014_upgrade_holiday_crosscheck_{STAMP}.json").read_text())

    def test_chukul_payloads_all_verified(self):
        self.assertEqual(self.corr_sum["payloads_verified"], 281)

    def test_gap_date_verdicts(self):
        gaps = {r["date"]: r for r in self.corr if r["kind"] == "gap"}
        self.assertEqual(len(gaps), 8)
        real = {"2012-09-27", "2013-03-03", "2014-02-05", "2014-03-13", "2016-09-04"}
        fake = {"2016-04-22", "2016-04-23", "2016-11-25"}
        for d in real:
            self.assertEqual(gaps[d]["corroboration_class"],
                             "CHUKUL_MULTI_SYMBOL_BAR_CORROBORATED", d)
            self.assertGreaterEqual(int(gaps[d]["chukul_symbols_with_bar"]), 30, d)
        for d in fake:
            self.assertEqual(gaps[d]["corroboration_class"], "NO_CHUKUL_BAR_EVIDENCE", d)
            self.assertEqual(int(gaps[d]["chukul_symbols_with_bar"]), 0, d)

    def test_all_targets_review_only(self):
        self.assertEqual(self.corr_sum["admitted_records"], 0)
        self.assertFalse(self.corr_sum["canonical_promotion_allowed"])

    def test_nine_floorsheet_gaps_all_filled(self):
        uncovered = set(self.coverage["verified_sessions_without_hf_floorsheet_2024_01_01_to_2026_08_26"])
        filled = {d["date"] for d in self.gapfill["dates"]}
        self.assertEqual(uncovered, filled)
        for d in self.gapfill["dates"]:
            self.assertGreater(d["contracts"], 50000)
            self.assertGreater(d["symbols"], 200)

    def test_hf_floorsheet_no_calendar_conflicts(self):
        self.assertEqual(self.coverage["classes"],
                         {"FLOORSHEET_COVERS_VERIFIED_OPEN": 603})

    def test_tail_extension_complete(self):
        self.assertEqual(len(self.tail["dates"]), 57)
        self.assertEqual(self.tail["dates"][0]["date"], "2026-08-27")
        self.assertEqual(self.tail["dates"][-1]["date"], "2026-11-27")
        self.assertTrue(all(d["contracts"] > 0 for d in self.tail["dates"]))

    def test_holiday_crosscheck_all_non_holiday(self):
        self.assertEqual(len(self.holiday["dates"]), 11)
        self.assertTrue(self.holiday["all_dates_non_holiday"])


if __name__ == "__main__":
    unittest.main()
