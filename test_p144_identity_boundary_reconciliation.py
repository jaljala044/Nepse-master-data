import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence" / "p144_identity_boundary_reconciliation_2026-12-01.json"


class P144IdentityBoundaryReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(EVIDENCE.read_text())

    def test_admitted_records_zero(self):
        self.assertEqual(self.data["admitted_records"], 0)
        self.assertFalse(self.data["production_eligible"])

    def test_eight_identity_cases_all_continuous(self):
        cases = self.data["identity_boundary_cases"]
        self.assertEqual(len(cases), 8)
        for case in cases:
            self.assertEqual(
                case["classification"], "CONTINUOUS_TRADING_THROUGH_EXCHANGE_START", case["symbol"]
            )
            self.assertTrue(case["continuous_through_start"])
            self.assertLess(case["boundary_window"]["max_close_jump_pct"], 20)
            self.assertTrue(case["chukul_sha256"])

    def test_disagreement_drivers_cover_unverified(self):
        cases = self.data["archive_disagreement_cases"]
        self.assertEqual(len(cases), self.data["summary"]["unverified_total"])
        for case in cases:
            self.assertTrue(case["disagreement_drivers"])
            self.assertEqual(case["resolution_path"], "NEEDS_PRIMARY_OR_INDEPENDENT_ADJUDICATION")


if __name__ == "__main__":
    unittest.main()
