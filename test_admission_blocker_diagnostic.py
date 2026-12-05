"""Regression tests for read-only admission diagnostics."""
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.admission_blocker_diagnostic import FIELDS, GATES, diagnose


class AdmissionBlockerDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ledger = self.root / "ledger.csv"
        self.summary = self.root / "summary.json"

    def row(self, day, **changes):
        r = dict.fromkeys(GATES, "VERIFIED")
        r.update(symbol="TEST", security_id="001", trade_date=day,
                 price_basis="RAW_UNADJUSTED", eligible="BLOCKED",
                 ca_clearance="UNVERIFIED", point_in_time="UNVERIFIED",
                 adjusted_series_eligible="UNVERIFIED",
                 turnover_evidence="SOURCE_TURNOVER_PRESENT_NOT_CARRIED")
        r.update(changes)
        return r

    def fixture(self, rows, **changes):
        with self.ledger.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        meta = {
            "kind": "canonical_record_certification",
            "methodology_version": "release_gate.v1",
            "ledger": self.ledger.name,
            "generation_id": "synthetic",
            "generation_manifest_sha256": "a" * 64,
            "records": len(rows),
            "eligible_records": sum(r["eligible"] == "ELIGIBLE" for r in rows),
            "blocked_records": sum(r["eligible"] == "BLOCKED" for r in rows),
            "raw_price_eligible_records": sum(r["raw_price_eligible"] == "VERIFIED" for r in rows),
            "gate_approval": {"legacy_plaintext_approval": True},
            "admitted_records": 0,
        }
        meta.update(changes)
        self.summary.write_text(json.dumps(meta), encoding="utf-8")
        self.pins = tuple(hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in (self.ledger, self.summary))

    def run_diagnostic(self):
        return diagnose(self.ledger, self.summary, *self.pins)

    def test_exact_overlapping_blockers_and_cohort(self):
        self.fixture([
            self.row("2020-01-01"),
            self.row("2020-01-02", turnover_evidence="SOURCE_TURNOVER_MISSING"),
            self.row("2020-01-03", ca_clearance="VERIFIED",
                     adjusted_series_eligible="VERIFIED"),
        ])
        result = self.run_diagnostic()
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["blockers"]["point_in_time"], 3)
        self.assertEqual(result["blockers"]["ca_clearance"], 2)
        self.assertEqual(result["pairwise_blocker_overlap"]["ca_clearance|point_in_time"], 2)
        self.assertEqual(result["raw_and_turnover_recovery_cohort"], 2)
        self.assertEqual(sum(result["exact_blocker_combinations"].values()), 3)
        self.assertFalse(result["authorization_verified_by_this_tool"])
        self.assertEqual(result["admitted_records"], 0)
        self.assertEqual(result["ledger_vs_strict_dimension_mismatches"], 0)

    def test_tampered_ledger(self):
        self.fixture([self.row("2020-01-01")])
        self.ledger.write_bytes(self.ledger.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.run_diagnostic()

    def test_tampered_summary(self):
        self.fixture([self.row("2020-01-01")])
        self.summary.write_bytes(self.summary.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.run_diagnostic()

    def test_duplicate_key(self):
        self.fixture([self.row("2020-01-01"), self.row("2020-01-01", symbol="OTHER")])
        with self.assertRaisesRegex(ValueError, "duplicate security/date"):
            self.run_diagnostic()

    def test_inconsistent_summary(self):
        self.fixture([self.row("2020-01-01")], records=2)
        with self.assertRaisesRegex(ValueError, "summary count mismatch"):
            self.run_diagnostic()

    def test_unsupported_methodology(self):
        self.fixture([self.row("2020-01-01")], methodology_version="unknown")
        with self.assertRaisesRegex(ValueError, "unsupported certification"):
            self.run_diagnostic()

    def test_nonzero_admission_rejected(self):
        self.fixture([self.row("2020-01-01")], admitted_records=1)
        with self.assertRaisesRegex(ValueError, "zero-admission"):
            self.run_diagnostic()

    def test_inconsistent_row_is_reported_not_promoted(self):
        self.fixture([self.row("2020-01-01", eligible="ELIGIBLE")])
        result = self.run_diagnostic()
        self.assertEqual(result["ledger_vs_strict_dimension_mismatches"], 1)
        self.assertFalse(result["admission_performed"])
        self.assertEqual(result["admitted_records"], 0)

    def test_input_files_unchanged(self):
        self.fixture([self.row("2020-01-01")])
        self.run_diagnostic()
        self.assertEqual(tuple(hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in (self.ledger, self.summary)), self.pins)


if __name__ == "__main__":
    unittest.main()
