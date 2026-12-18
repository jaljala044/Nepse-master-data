#!/usr/bin/env python3
"""P346 final-integration artifact consistency tests."""
import csv
import gzip
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


class TestP346Artifacts(unittest.TestCase):
    def test_repro_verified(self):
        d = json.loads((EV / "p346_reproducibility_2026-12-04.json")
                       .read_text())
        self.assertEqual(d["reproducibility_verdict"], "VERIFIED")
        self.assertEqual(d["checks"]["input_sha256"]
                         ["mismatch_count"], 0)
        self.assertEqual(d["checks"]["input_sha256"]
                         ["dates_checked"], 703)
        self.assertTrue(all(v["match"] for v in
                            d["checks"]["output_sha256"].values()))

    def test_tolerance_only_never_promoted(self):
        s = json.loads((EV / "p346_tolerance_only_reconciliation_"
                        "2026-12-04.json").read_text())
        self.assertEqual(s["record_count"], 347)
        self.assertIn("non-exact", s["interpretation"])
        with (EV / "p346_tolerance_only_detail_2026-12-04.csv") \
                .open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 347)
        self.assertTrue(all(r["admitted_records"] == "0"
                            for r in rows))

    def test_window_validation_clean(self):
        d = json.loads((EV / "p346_window_validation_2026-12-04.json")
                       .read_text())
        self.assertEqual(d["recompute_mismatch_count"], 0)
        self.assertEqual(d["restricted_propagation_failure_count"], 0)
        self.assertEqual(d["participation_out_of_bounds"], 0)

    def test_restricted_matrix_covers_unresolved(self):
        d = json.loads((EV / "p346_restricted_window_matrix_"
                        "2026-12-04.json").read_text())
        self.assertEqual(len(d["unresolved_restricted_dates"]), 12)
        w2 = d["windows"]["2Y"]
        self.assertEqual(w2["unresolved_missing_count"], 2)
        for w in ("1D", "1W", "1M", "3M", "6M", "1Y"):
            self.assertEqual(d["windows"][w]
                             ["unresolved_missing_count"], 0)

    def test_window_csv_schema_and_anchor(self):
        with (EV / "p346_broker_window_exact_2026-12-04.csv") \
                .open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 93)
        self.assertTrue(all(r["anchor_date"] == "2026-11-27"
                            for r in rows))
        self.assertTrue(all(r["admitted_records"] == "0"
                            for r in rows))
        self.assertTrue(all(r["methodology_version"] == "p346-v1"
                            for r in rows))

    def test_handoffs_hash_bound(self):
        for name in ("p346_agent8_bundle_handoff_2026-12-04.json",
                     "p346_agent9_integration_handoff_2026-12-04.json"):
            d = json.loads((EV / name).read_text())
            self.assertEqual(d["admitted_records"], 0)
            self.assertFalse(d["production_activation"])
            for k, v in d["payload_candidates"].items():
                if v["committed"]:
                    self.assertIsNotNone(v["sha256"], k)


if __name__ == "__main__":
    unittest.main()
