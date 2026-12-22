"""Regression pins for agent6 market index acquisition outputs."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


class MarketIndexAcquisitionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(
            (EV / "agent6_market_index_acquisition_2026-12-01.json")
            .read_text())
        cls.idx = list(csv.DictReader(
            open(EV / "agent6_sector_index_acquired_2026-12-01.csv")))
        cls.ms = list(csv.DictReader(
            open(EV / "agent6_market_summary_official_2025_2026.csv")))
        cls.health = list(csv.DictReader(
            open(EV / "agent6_market_health_inputs_2026-12-01.csv")))

    def test_admitted_zero(self):
        self.assertEqual(self.report["admitted_records"], 0)
        self.assertFalse(self.report["production_activation"])

    def test_index_records_new_and_provenanced(self):
        self.assertGreater(len(self.idx), 1000)
        for r in self.idx:
            self.assertEqual(len(r["source_file_sha256"]), 64)
            self.assertIn(r["acquisition"],
                          ("NEW_TAIL_BEYOND_HF_COVERAGE",
                           "SOURCE_GAP_BACKFILL"))
            # no records before scope or before sector inception implied
            self.assertGreaterEqual(r["date"], "2015-01-01")
        # all emitted rows must NOT already exist in sector_history
        sh = {(r["date"], r["sector"]) for r in csv.DictReader(
            open(ROOT / "verified/sector/sector_history.csv"))}
        for r in self.idx:
            self.assertNotIn((r["date"], r["sector"]), sh)

    def test_overlap_calibration_recorded(self):
        oc = self.report["index_acquisition"]["overlap_calibration"]
        self.assertGreater(oc["joined_rows"], 30000)
        self.assertEqual(oc["median_rel"], 0.0)

    def test_market_summary_depth_and_empty_fields(self):
        self.assertEqual(len(self.ms), 229)
        dates = sorted(r["business_date"] for r in self.ms)
        self.assertEqual(dates[0], "2025-11-27")
        self.assertEqual(dates[-1], "2026-11-27")
        for r in self.ms:
            for f in ("advancers", "decliners", "unchanged", "market_cap"):
                self.assertEqual(r[f], "")
            self.assertEqual(len(r["source_file_sha256"]), 64)

    def test_health_inputs_point_in_time(self):
        self.assertGreater(len(self.health), 2500)
        self.assertTrue(all(r["date"] >= "2015-01-01"
                            for r in self.health))
        for r in self.health:
            if r["turnover_floorsheet_scope"]:
                self.assertIn("FLOORSHEET_SCOPE",
                              r["turnover_coverage_class"])
            else:
                self.assertEqual(r["turnover_coverage_class"], "")
            self.assertEqual(r["new_high_low"],
                             "NOT_COMPUTED_52W_PROXIES_ABSENT")
        # official turnover only where summary exists
        off = [r for r in self.health if r["turnover_official_market_npr"]]
        self.assertTrue(all(r["date"] >= "2025-11-27" for r in off))


if __name__ == "__main__":
    unittest.main()
