import csv
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools/p131_lifecycle_first_trade_sweep.py"
spec = importlib.util.spec_from_file_location("p131_sweep", TOOL)
p131 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p131)


class TestPureHelpers(unittest.TestCase):
    def test_file_date_underscore_name(self):
        self.assertEqual(p131.file_date(Path("NEPSE_data/2019/2019_10_01_floorsheet.csv")), "2019-10-01")

    def test_first_pos_from_pairs(self):
        self.assertEqual(p131.first_pos_from_pairs([("2020-01-01", 0), ("2020-01-02", 5)]), "2020-01-02")
        self.assertEqual(p131.first_pos_from_pairs([("2020-01-01", 0)]), "")

    def test_validate_first_set_pass(self):
        rec = {
            "date": "2019-10-01",
            "contracts": [
                {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
                {"contract": "2019100101003230", "qty": 5, "rate": 141.0, "amount": 705.0, "row_date": "2019-10-01", "buyer": "3", "seller": "4"},
            ],
            "seen_rows": 2,
            "nonpositive_rows": 0,
        }
        out = p131.validate_first_set(rec, "verified_open")
        self.assertTrue(out["validation_pass"])
        self.assertEqual(out["contracts"], 2)
        self.assertEqual(out["volume"], 15)
        self.assertEqual(out["price_min"], 130.0)
        self.assertEqual(out["price_max"], 141.0)

    def test_validate_first_set_rejects_duplicate_ids(self):
        rec = {
            "date": "2019-10-01",
            "contracts": [
                {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
                {"contract": "2019100101003229", "qty": 5, "rate": 141.0, "amount": 705.0, "row_date": "2019-10-01", "buyer": "3", "seller": "4"},
            ],
            "seen_rows": 2,
            "nonpositive_rows": 0,
        }
        self.assertFalse(p131.validate_first_set(rec, "verified_open")["validation_pass"])


class TestGeneratedEvidence(unittest.TestCase):
    OUT = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30"

    def setUp(self):
        if not (self.OUT / "summary.json").exists():
            self.skipTest("p131 sweep evidence not generated")
        self.summary = json.loads((self.OUT / "summary.json").read_text())
        with open(self.OUT / "symbol_level_first_trade_sweep.csv", newline="") as f:
            self.rows = list(csv.DictReader(f))

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)
        self.assertTrue(all(r["admitted_records"] == "0" for r in self.rows))

    def test_sapdbl_reconciled_without_canonical_change(self):
        rec = self.summary["sapdbl_reconciliation"]
        self.assertEqual(rec["first_executed_trade_date"], "2019-10-01")
        self.assertEqual(rec["lifecycle_evidence_status"], "verified_secondary_notice")
        self.assertFalse(rec["canonical_security_master_changed"])
        sapdbl = next(r for r in self.rows if r["symbol"] == "SAPDBL")
        self.assertEqual(sapdbl["proposed_first_executed_trade_date"], "2019-10-01")
        self.assertEqual(sapdbl["floorsheet_first_positive_date"], "2019-10-01")

    def test_proposals_require_multi_independent_agreement(self):
        for r in self.rows:
            if r["proposed_first_executed_trade_date"]:
                self.assertGreaterEqual(int(r["independent_agree_count"]), 2, r["symbol"])
                self.assertEqual(r["contract_validation"], "PASS", r["symbol"])
                self.assertEqual(r["session_status"], "verified_open", r["symbol"])


if __name__ == "__main__":
    unittest.main()
