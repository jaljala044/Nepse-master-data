import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV = ROOT / "evidence/hidden_first_trade_corrections_2026-11-30.csv"
JS = ROOT / "evidence/hidden_first_trade_corrections_2026-11-30.json"


class TestHiddenFirstTradeCorrections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CSV.exists():
            raise unittest.SkipTest("corrections evidence not generated")
        cls.rows = {r["symbol"]: r for r in csv.DictReader(open(CSV, newline=""))}
        cls.summary = json.loads(JS.read_text())

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)

    def test_all_five_corrected(self):
        self.assertEqual(self.summary["suspects_checked"], 5)
        self.assertTrue(self.summary["all_confirmed_by_floorsheet_and_chukul"])
        expected = {
            "GLH": "2021-03-16", "GMLI": "2025-02-09", "KSBBL": "2017-09-12",
            "MLBSL": "2021-03-16", "TSHL": "2023-08-13",
        }
        for sym, d in expected.items():
            self.assertEqual(self.rows[sym]["corrected_earliest_trade_candidate"], d)
            self.assertLess(d, self.rows[sym]["sweep_earliest_observed"])

    def test_every_correction_has_floorsheet_and_chukul_evidence(self):
        for sym, r in self.rows.items():
            for det in json.loads(r["detail_json"]):
                if det["date"] in r["confirmed_trade_dates"].split("|"):
                    self.assertTrue(det["floorsheet_hits"], (sym, det["date"]))
                    self.assertIsNotNone(det["chukul_bar"], (sym, det["date"]))

    def test_gmli_two_hidden_dates(self):
        self.assertEqual(self.rows["GMLI"]["confirmed_trade_dates"], "2025-02-09|2025-02-10")

    def test_no_proposal_symbols_affected(self):
        # none of the corrected symbols were P131 proposal candidates
        for sym in self.rows:
            self.assertNotEqual(sym, "SYPNL")


if __name__ == "__main__":
    unittest.main()
