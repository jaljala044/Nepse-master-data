import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class FloorsheetMismatchBasisTest(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(
            (ROOT / "evidence" /
             "floorsheet_mismatch_basis_2026-11-29.json").read_text())

    def test_verdicts_cover_all_rows(self):
        self.assertEqual(
            sum(self.d["verdicts"].values()), self.d["mismatch_rows"])

    def test_basis_dominates_anomaly(self):
        v = self.d["verdicts"]
        basis = (v.get("PRICE_BASIS_CONSTANT_RATIO", 0)
                 + v.get("PRICE_BASIS_STEPPED_RATIO", 0))
        self.assertGreater(basis, v.get("GENUINE_ANOMALY", 0))

    def test_no_admission(self):
        self.assertEqual(self.d["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
