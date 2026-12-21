import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence/nimb_ticker_reuse_boundary_2026-11-30.json"
EVID_CSV = ROOT / "evidence/nimb_ticker_reuse_boundary_2026-11-30.csv"


class TestNimbTickerReuseBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not EVID.exists():
            raise unittest.SkipTest("boundary evidence not generated")
        cls.summary = json.loads(EVID.read_text())
        with open(EVID_CSV, newline="") as f:
            cls.metrics = {r["metric"]: r["value"] for r in csv.DictReader(f)}

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)

    def test_clean_boundary(self):
        self.assertTrue(self.summary["clean_ticker_reuse_boundary"])
        self.assertEqual(self.summary["boundary_date"], "2023-02-23")

    def test_boundary_structure(self):
        ch = self.summary["chukul"]
        self.assertEqual(ch["predecessor_last_bar"], "2023-01-10")
        self.assertEqual(ch["successor_first_bar"], "2023-02-23")
        self.assertEqual(ch["boundary_window_bars"], 0)
        self.assertEqual(ch["gap_days"], 44)
        # no trading-day gaps other than known market closures inside eras
        self.assertTrue(all(g["gap_days"] >= 11 for g in ch["trading_gaps_over_10d"]))

    def test_floorsheet_silence_pre_boundary(self):
        self.assertEqual(self.summary["floorsheet_nimb_transactions_pre_boundary"], 0)
        for f in self.summary["floorsheet_tape"]:
            if f.get("available"):
                self.assertEqual(f["nimb_transactions_pre_boundary"], 0, f["archive"])

    def test_price_regime_break(self):
        pre = self.summary["chukul"]["predecessor"]
        post = self.summary["chukul"]["successor"]
        self.assertGreater(pre["close_median"], post["close_median"])
        self.assertGreater(pre["bars"], post["bars"])

    def test_metrics_csv_consistent(self):
        self.assertEqual(self.metrics["clean_ticker_reuse_boundary"], "True")
        self.assertEqual(self.metrics["floorsheet_nimb_transactions_pre_2023_02_23"], "0")
        self.assertEqual(self.metrics["predecessor_last_bar"], "2023-01-10")
        self.assertEqual(self.metrics["successor_first_bar"], "2023-02-23")


if __name__ == "__main__":
    unittest.main()
