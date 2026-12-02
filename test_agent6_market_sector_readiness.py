"""Regression pins for agent6 market/sector readiness outputs."""
import csv
import json
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


class MarketSectorReadinessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readiness = json.loads(
            (EV / "agent6_market_sector_readiness_2026-12-01.json").read_text())
        cls.handoff = json.loads(
            (EV / "agent6_market_sector_handoff_v1.json").read_text())
        cls.turnover_path = EV / "agent6_market_turnover_daily_2015_2026.csv"
        cls.smap_path = EV / "agent6_sector_symbol_map_snapshot_2026-12-01.csv"
        cls.turnover = list(csv.DictReader(open(cls.turnover_path)))
        cls.smap = list(csv.DictReader(open(cls.smap_path)))

    def test_readiness_admitted_zero(self):
        self.assertEqual(self.readiness["admitted_records"], 0)
        self.assertFalse(self.readiness["production_activation"])

    def test_turnover_coverage(self):
        self.assertGreater(len(self.turnover), 2000)
        self.assertEqual(self.turnover[0]["trade_date"], "2015-01-01")
        # monotonic dates
        dates = [r["trade_date"] for r in self.turnover]
        self.assertEqual(dates, sorted(dates))
        # every row classified
        for r in self.turnover:
            self.assertTrue(r["coverage_class"].startswith(
                ("FLOORSHEET_SCOPE_FILE_NOMINAL",
                 "FLOORSHEET_SCOPE_")))
            self.assertEqual(r["scope"],
                             "FLOORSHEET_EQUITY_UNIVERSE_NOT_TOTAL_MARKET")
            self.assertEqual(len(r["source_file_sha256"]), 64)

    def test_turnover_dedup_invariant(self):
        for r in self.turnover:
            self.assertEqual(
                int(r["raw_contract_rows"]),
                int(r["unique_contracts"])
                + int(r["duplicate_rows_identical"])
                + int(r["conflicting_contract_rows_rejected"])
                + int(r["quarantined_malformed_rows"]))
            self.assertGreaterEqual(int(r["unique_contracts"]), 0)

    def test_turnover_values_positive(self):
        vals = [Decimal(r["market_turnover_dedup_npr"])
                for r in self.turnover if int(r["unique_contracts"]) > 0]
        self.assertTrue(all(v >= 0 for v in vals))
        self.assertTrue(any(v > 0 for v in vals))

    def test_sector_map_snapshot_flagged(self):
        self.assertGreater(len(self.smap), 100)
        for r in self.smap:
            self.assertIn("POINT_IN_TIME", r["effective_dating"])
            self.assertTrue(r["warning"])
        self.assertTrue(any(r["lifecycle_verified"] == "True"
                            for r in self.smap))

    def test_handoff_contract(self):
        self.assertEqual(self.handoff["version"],
                         "agent6_market_sector_handoff_v1")
        self.assertIn("for_agent2", self.handoff)
        self.assertIn("for_agent5", self.handoff)
        self.assertEqual(self.handoff["admitted_records"], 0)
        self.assertTrue(self.handoff["eligibility_restrictions"])

    def test_artifact_audits_present(self):
        names = {a["artifact"] for a in self.readiness["artifact_audits"]}
        self.assertEqual(names, {
            "sector_history", "sector_data_daily", "market_breadth_daily",
            "market_summary_daily", "sector_rotation_weekly",
            "sector_rotation_monthly"})
        for a in self.readiness["artifact_audits"]:
            self.assertEqual(a["status"], "PRESENT")


if __name__ == "__main__":
    unittest.main()
