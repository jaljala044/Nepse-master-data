"""Offline adversarial tests for SHA-bound, read-only ledger audit."""
from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.audit_certification_blockers import (
    IntegrityError, REQUIRED, audit,
)

LOGICAL = "certification/canonical_record_certification.csv"
PAYLOAD = "evidence/payload/certification/canonical_record_certification.csv"


class CertificationBlockerAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / PAYLOAD
        self.file.parent.mkdir(parents=True)
        self.manifest_path = Path("evidence/generation.json")
        (self.root / self.manifest_path).parent.mkdir(parents=True, exist_ok=True)
        self.record = dict.fromkeys(REQUIRED, "VERIFIED")
        self.record.update({
            "symbol": "AAA", "security_id": "1",
            "trade_date": "2026-11-27",
            "price_basis": "RAW_UNADJUSTED",
            "ca_clearance": "UNVERIFIED",
            "point_in_time": "UNVERIFIED",
            "adjusted_series_eligible": "UNVERIFIED",
            "turnover_evidence": "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
            "eligible": "BLOCKED",
        })

    def write(self, records, **overrides):
        with self.file.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=REQUIRED,
                                    lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
        data = self.file.read_bytes()
        item = {
            "path": LOGICAL,
            "payload_path": PAYLOAD,
            "present": True,
            "hash_ok": True,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "rows": len(records),
        }
        item.update(overrides)
        (self.root / self.manifest_path).write_text(
            json.dumps({"files": [item]}), encoding="utf-8")

    def run_audit(self):
        return audit(self.root, self.manifest_path, LOGICAL)

    def test_exact_intersection_not_additive(self):
        second = {**self.record, "symbol": "BBB", "security_id": "2",
                  "turnover_evidence": "SOURCE_TURNOVER_MISSING"}
        self.write([self.record, second])
        result = self.run_audit()
        self.assertEqual(result["records"], 2)
        self.assertEqual(result["unique_record_keys"], 2)
        self.assertEqual(result["eligible_in_ledger"], 0)
        self.assertEqual(result["blocked_in_ledger"], 2)
        self.assertEqual(result["symbols"], 2)
        self.assertEqual(result["earliest_trade_date"], "2026-11-27")
        self.assertEqual(len(result["blocking_cohorts"]), 2)
        self.assertEqual(sum(result["blocking_cohorts"].values()), 2)
        self.assertEqual(
            result["dimension_statuses"]["turnover_evidence"]
                  ["SOURCE_TURNOVER_MISSING"], 1)

    def test_tampered_bytes_rejected_before_result(self):
        self.write([self.record])
        self.file.write_bytes(self.file.read_bytes() + b"tamper")
        with self.assertRaisesRegex(IntegrityError, "sha256_or_size"):
            self.run_audit()

    def test_duplicate_keys_rejected_even_with_valid_hash(self):
        self.write([self.record, self.record])
        with self.assertRaisesRegex(IntegrityError, "duplicate_record_key"):
            self.run_audit()

    def test_claimed_eligible_with_missing_ca_rejected(self):
        self.write([{**self.record, "eligible": "ELIGIBLE"}])
        with self.assertRaisesRegex(IntegrityError, "eligible_row"):
            self.run_audit()

    def test_declared_count_mismatch_rejected(self):
        self.write([self.record], rows=2)
        with self.assertRaisesRegex(IntegrityError, "declared_rows"):
            self.run_audit()

    def test_source_path_escape_rejected(self):
        self.write([self.record], payload_path="../outside.csv")
        with self.assertRaises((ValueError, OSError)):
            self.run_audit()


if __name__ == "__main__":
    unittest.main()
