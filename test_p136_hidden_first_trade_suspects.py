import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUDIT = ROOT / "evidence/kaggle_floorsheet_coverage_audit_2026-11-30"
SWEEP = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv"


class TestHiddenFirstTradeSuspects(unittest.TestCase):
    CSV = AUDIT / "hidden_first_trade_suspects.csv"
    JS = AUDIT / "hidden_first_trade_suspects.json"

    def setUp(self):
        if not self.CSV.exists():
            self.skipTest("suspect evidence not generated")
        with open(self.CSV, newline="") as f:
            self.rows = list(csv.DictReader(f))
        self.summary = json.loads(self.JS.read_text())

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)

    def test_counts_consistent(self):
        c = self.summary["counts"]
        self.assertEqual(c["suspect_rows"], len(self.rows))
        self.assertEqual(c["with_hidden_missing_dates"],
                         sum(1 for r in self.rows if int(r["hidden_missing_date_count"]) > 0))
        self.assertEqual(c["with_wrong_content_dates"],
                         sum(1 for r in self.rows if r["wrong_content_dates_in_window"]))
        self.assertEqual(c.get("proposals_affected", 0), 0)

    def test_every_suspect_has_a_window_defect(self):
        for r in self.rows:
            self.assertTrue(r["hidden_missing_dates"] or r["wrong_content_dates_in_window"], r["symbol"])
            self.assertIn(r["risk"], ("FALSE_LATE_FIRST_TRADE_POSSIBLE", "OBSERVATION_POLLUTION_ONLY"))

    def test_symbols_exist_in_sweep(self):
        with open(SWEEP, newline="", encoding="utf-8-sig") as f:
            sweep_syms = {r["symbol"] for r in csv.DictReader(f)}
        for r in self.rows:
            self.assertIn(r["symbol"], sweep_syms)

    def test_no_proposal_rows_flagged(self):
        for r in self.rows:
            self.assertEqual(r["proposed_first_executed_trade_date"], "")


if __name__ == "__main__":
    unittest.main()
