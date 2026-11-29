import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"


def _dict_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class Fail72AdjudicationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = _dict_rows(
            EVIDENCE / "fail72_archive_adjudication_2026-11-29.csv")
        cls.summary = json.loads(
            (EVIDENCE / "fail72_archive_adjudication_2026-11-29.json")
            .read_text())

    def test_scope_is_fail72(self):
        self.assertEqual(len(self.rows), 72)
        self.assertEqual(self.summary["n"], 72)

    def test_resolved_counts(self):
        from collections import Counter
        c = Counter(r["final_class"] for r in self.rows)
        self.assertEqual(c["RESOLVED_CHUKUL_SHAREHUB_2SRC"], 52)
        self.assertEqual(c["NO_VALID_ARCHIVE"], 20)

    def test_no_full_ledger_match(self):
        # chukul never reproduces the ledger 4/4 on FAIL keys
        self.assertFalse(any(":4/4" in r["chukul_npt_adj"]
                             for r in self.rows))


class GapKeyFloorsheetDerivationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = _dict_rows(
            EVIDENCE / "gap_key_floorsheet_derived_ohlcv_2026-11-29.csv")
        cls.summary = json.loads(
            (EVIDENCE / "gap_key_floorsheet_derived_ohlcv_2026-11-29.json")
            .read_text())

    def test_all_655_keys_derived(self):
        self.assertEqual(len(self.rows), 655)
        self.assertEqual(self.summary["derived_rows"], 655)
        self.assertEqual(self.summary["missing_floorsheet_files"], [])

    def test_geometry_and_lot_columns(self):
        for r in self.rows:
            o, h, l, c = (float(r[k]) for k in
                          ("derived_open", "derived_high",
                           "derived_low", "derived_close"))
            self.assertLessEqual(l, min(o, c))
            self.assertLessEqual(max(o, c), h)
            self.assertGreaterEqual(int(r["n_trades"]), 1)

    def test_derived_values_are_evidence_only(self):
        self.assertTrue(all(r["status"] ==
                            "DERIVED_OHLCV_FROM_FLOORSHEET_TRADES"
                            for r in self.rows))
        self.assertEqual(self.summary["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
