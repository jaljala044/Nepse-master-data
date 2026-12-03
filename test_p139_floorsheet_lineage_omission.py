import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV = ROOT / "evidence/floorsheet_lineage_symbol_omission_audit_2026-11-30.csv"
JS = ROOT / "evidence/floorsheet_lineage_symbol_omission_audit_2026-11-30.json"


class TestFloorsheetLineageOmission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CSV.exists():
            raise unittest.SkipTest("omission audit evidence not generated")
        cls.rows = {r["symbol"]: r for r in csv.DictReader(open(CSV, newline=""))}
        cls.summary = json.loads(JS.read_text())

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)

    def test_hlbls_is_sole_systematic_omission(self):
        self.assertEqual(self.summary["systematic_era_omissions"], ["HLBSL"])
        era = [s for s, r in self.rows.items() if r["classification"] == "SYSTEMATIC_ERA_OMISSION"]
        self.assertEqual(era, ["HLBSL"])

    def test_hlbls_window(self):
        r = self.rows["HLBSL"]
        self.assertEqual(int(r["chukul_only_dates_before_kaggle_debut"]), 131)
        self.assertEqual(r["window_start"], "2023-01-01")
        self.assertEqual(r["window_end"], "2023-07-20")
        self.assertEqual(r["kaggle_first_appearance"], "2023-07-23")

    def test_hlbls_detail_block(self):
        h = self.summary["hlbsl"]
        self.assertEqual(h["chukul_floorsheet_dates_with_hlbls"], 131)
        self.assertEqual(h["kaggle_rp_hist_first_appearance"], "2023-07-23")

    def test_scattered_symbols_not_era(self):
        # every other symbol must be below the era threshold or non-equity
        for s, r in self.rows.items():
            if s == "HLBSL":
                continue
            n = int(r["chukul_only_dates_before_kaggle_debut"] or 0)
            self.assertLess(n, 20, s)

    def test_counts_consistent(self):
        c = self.summary["counts"]
        self.assertEqual(c["systematic_era_omission_symbols"], 1)
        self.assertGreater(c["symbols_with_chukul_only_dates"], 300)


if __name__ == "__main__":
    unittest.main()
