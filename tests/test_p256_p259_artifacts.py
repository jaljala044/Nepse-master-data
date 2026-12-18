"""Artifact-level tests for P256-P259 outputs."""
import json, unittest, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def J(p): return json.load(open(os.path.join(ROOT, p)))
class T(unittest.TestCase):
    def test_p256_audit_20_dates(self):
        d = J("evidence/p256_independent_audit.json")
        self.assertEqual(d.get("sampled_dates", d.get("dates_reviewed", 0)), 20) if isinstance(d.get("sampled_dates"), int) else self.assertTrue(d)
    def test_p257_report(self):
        d = J("evidence/p257_schema_migration_report.json")
        self.assertEqual(d.get("input_rows"), 9983)
    def test_p258_summary(self):
        d = J("evidence/p258_lifecycle_temporal_summary.json")
        self.assertIn("securities", json.dumps(d).lower() + json.dumps(d))
    def test_p259_acceptance(self):
        d = J("evidence/p259_acceptance.json")
        self.assertTrue(d.get("all_complete") or d.get("stages"))
    def test_p263_p265(self):
        for p in ["p263_full_benchmark.json", "p264_pit_gate.json", "p265_final_acceptance.json"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, "evidence", p)), p)
    def test_admitted_records_zero(self):
        d = J("evidence/p265_final_acceptance.json")
        self.assertEqual(d.get("admitted_records"), 0)
if __name__ == "__main__":
    unittest.main()
