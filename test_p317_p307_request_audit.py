"""Regression tests for the P317 independent P307 request-package audit.

Verifies the committed audit artifact is a PASS and that the auditor itself
fails closed on tampered evidence (mutated votes, wrong gap sets, missing
approval gates). Read-only with respect to repository evidence: tamper cases
run against a temporary copy.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import p317_p307_request_audit as audit_mod

EVIDENCE = ROOT / "evidence"
AUDIT_JSON = EVIDENCE / "p317_p307_request_audit_2026-12-19.json"

P307_FILES = (
    [f"p307_corrected_records_batch_{i:02d}_2026-12-01.csv" for i in range(15)]
    + [f"p307_admission_requests_batch_{i:02d}_2026-12-01.json" for i in range(15)]
    + ["p307_verified_value_recovery_2026-12-01.json",
       "p301_ohlcv_conflict_adjudication_2026-12-01.csv"]
)


def _copy_evidence(dest: Path) -> None:
    for name in P307_FILES:
        shutil.copy2(EVIDENCE / name, dest / name)


class TestP317AuditArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = json.loads(AUDIT_JSON.read_text())

    def test_audit_artifact_passes_with_expected_totals(self):
        self.assertTrue(AUDIT_JSON.exists())
        self.assertEqual(self.result["verdict"], "PASS")
        self.assertEqual(self.result["violation_count"], 0)
        self.assertEqual(self.result["requests"], 1352)
        self.assertEqual(self.result["field_rows"], 9464)
        self.assertEqual(self.result["admitted_records"], 0)
        self.assertFalse(self.result["production_activation"])
        self.assertEqual(self.result["batches_checked"]["corrected_records"], 15)
        self.assertEqual(self.result["batches_checked"]["admission_requests"], 15)

    def test_rerun_is_deterministic_pass(self):
        result = audit_mod.audit()
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["violation_count"], 0)


class TestP317TamperDetection(unittest.TestCase):
    def _audit_copy(self, mutate):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            _copy_evidence(dest)
            mutate(dest)
            with mock.patch.object(audit_mod, "EVIDENCE", dest):
                return audit_mod.audit()

    def test_mutated_supporting_vote_is_detected(self):
        def mutate(dest):
            path = dest / "p307_admission_requests_batch_00_2026-12-01.json"
            doc = json.loads(path.read_text())
            doc["requests"][0]["evidence"]["open"]["all_votes"]["G_CHUKUL"] = 999999
            path.write_text(json.dumps(doc))
        result = self._audit_copy(mutate)
        self.assertEqual(result["verdict"], "FAIL")
        self.assertTrue(any("supporting" in v for v in result["violations"]))

    def test_dropped_approval_requirement_is_detected(self):
        def mutate(dest):
            path = dest / "p307_admission_requests_batch_03_2026-12-01.json"
            doc = json.loads(path.read_text())
            doc["requests"][0]["requires"] = "none"
            path.write_text(json.dumps(doc))
        result = self._audit_copy(mutate)
        self.assertEqual(result["verdict"], "FAIL")
        self.assertTrue(any("independent-approval" in v for v in result["violations"]))

    def test_nonzero_admission_flag_is_detected(self):
        def mutate(dest):
            path = dest / "p307_admission_requests_batch_05_2026-12-01.json"
            doc = json.loads(path.read_text())
            doc["requests"][0]["admitted_records"] = 1
            path.write_text(json.dumps(doc))
        result = self._audit_copy(mutate)
        self.assertEqual(result["verdict"], "FAIL")
        self.assertTrue(any("admitted_records" in v for v in result["violations"]))

    def test_missing_p301_gap_is_detected(self):
        def mutate(dest):
            path = dest / "p307_corrected_records_batch_14_2026-12-01.csv"
            lines = path.read_text().splitlines()
            path.write_text("\n".join(lines[:-8]) + "\n")  # drop last record's 7 fields + header? keep header
        result = self._audit_copy(mutate)
        self.assertEqual(result["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
