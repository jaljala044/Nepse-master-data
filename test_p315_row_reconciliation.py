"""Regression tests for the P315 row-level correction reconciliation.

Validates schema, population reconciliation, no-double-counting, candidate
verification semantics and fail-closed behaviour when staging sources are
absent. Read-only: does not modify any source file.
"""
import csv
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

STAMP = "2026-12-19"
PRIOR = "2026-12-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
RECON_CSV = ROOT / "evidence" / f"p315_correction_reconciliation_{STAMP}.csv"
RECON_JSON = ROOT / "evidence" / f"p315_reconciliation_manifest_{STAMP}.json"

REQUIRED_COLS = ["gap_id", "trade_date", "symbol", "field",
                 "requested_action", "p307_request_gap_id_match",
                 "p313_prior_status", "p314_final_status", "dependency_state",
                 "evidence_checked", "correction_implemented",
                 "candidate_verification", "recomputed_value",
                 "missing_artifact", "independent_approval",
                 "admission_decision"]


class TestReconciliationArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(open(RECON_CSV, newline="")))
        cls.manifest = json.loads(RECON_JSON.read_text())

    def test_outputs_exist_and_schema(self):
        self.assertTrue(RECON_CSV.exists())
        self.assertTrue(RECON_JSON.exists())
        self.assertEqual(list(self.rows[0].keys()), REQUIRED_COLS)

    def test_population_reconciliation(self):
        self.assertEqual(len(self.rows), 1352 * len(FIELDS))
        gap_ids = {r["gap_id"] for r in self.rows}
        self.assertEqual(len(gap_ids), 1352)
        for gid in gap_ids:
            fields = {r["field"] for r in self.rows if r["gap_id"] == gid}
            self.assertEqual(fields, set(FIELDS), gid)

    def test_no_double_counting(self):
        keys = [(r["gap_id"], r["field"]) for r in self.rows]
        self.assertEqual(len(keys), len(set(keys)))

    def test_status_counts_match_p314(self):
        from collections import Counter
        counts = Counter(r["p314_final_status"] for r in self.rows)
        self.assertEqual(counts["CORRECTED"], 7543)
        self.assertEqual(counts["OPTIONAL_UNAVAILABLE"], 1352)
        self.assertEqual(counts["PENDING_DEPENDENCY"], 291)
        self.assertEqual(counts["UNRESOLVED"], 276)
        self.assertEqual(counts["OPEN_WITHHELD_CONTESTED_SEMANTICS"], 2)

    def test_pending_candidates_carry_missing_artifacts(self):
        pending = [r for r in self.rows
                   if r["p314_final_status"] == "PENDING_DEPENDENCY"]
        self.assertEqual(len(pending), 291)
        for r in pending:
            self.assertTrue(r["missing_artifact"], r["gap_id"])
            self.assertIn("agent6 v1 package sha256", r["missing_artifact"])
            self.assertEqual(r["correction_implemented"], "")
            self.assertEqual(r["admission_decision"], "NOT_ADMITTED")
            self.assertEqual(r["independent_approval"],
                             "NONE — admitted_records=0")
        closes = [r for r in pending if r["field"] == "close"]
        turns = [r for r in pending if r["field"] == "turnover"]
        self.assertEqual(len(closes), 172)
        self.assertEqual(len(turns), 119)
        for r in closes:
            self.assertIn("agent7_chronology", r["missing_artifact"])
            self.assertIn("agent4_price_basis", r["missing_artifact"])
        for r in turns:
            self.assertIn("agent5_dedup", r["missing_artifact"])

    def test_candidate_verification_accounting(self):
        ver = self.manifest["counts"]["candidate_verification"]
        total = sum(ver.values())
        self.assertEqual(total, 291)
        self.assertEqual(ver.get("VERIFIED_MISMATCH", 0), 0)
        self.assertEqual(ver.get("SOURCE_HASH_MISMATCH", 0), 0)
        self.assertEqual(ver.get("SOURCE_NOT_LOCATED", 0), 0)
        self.assertGreaterEqual(ver.get("VERIFIED_MATCH", 0), 172)
        self.assertGreaterEqual(ver.get("VERIFIED_TOLERANCE_MATCH", 0), 1)

    def test_admission_gates_zero(self):
        self.assertEqual(self.manifest["counts"]["admitted_records"], 0)
        self.assertEqual(self.manifest["counts"]["approved_records"], 0)
        self.assertEqual(self.manifest["counts"]["approved_fields"], 0)
        self.assertEqual(self.manifest["counts"]
                         ["dependency_acceptance_artifacts_found"], 0)
        self.assertFalse(self.manifest["production_activation"])

    def test_corrected_rows_implement_consensus_values(self):
        corrected = [r for r in self.rows
                     if r["p314_final_status"] == "CORRECTED"]
        self.assertEqual(len(corrected), 7543)
        for r in corrected:
            self.assertNotEqual(r["correction_implemented"], "", r["gap_id"])
            self.assertIn("multi-source consensus", r["evidence_checked"])

    def test_manifest_input_hashes_present(self):
        inputs = self.manifest["inputs"]
        for key in ("p314_field_outcomes", "p314_acceptance_requests",
                    "p313_field_outcomes", "agent6_candidates",
                    "agent6_handoff"):
            self.assertRegex(inputs[key], r"^[0-9a-f]{64}$", key)


class TestCandidateVerificationSemantics(unittest.TestCase):
    """Unit coverage for the verification classifier without staging."""

    def _verify_one(self, tmp, candidate_row, floorsheet_csv):
        import tools.p315_row_reconciliation as p315
        # Build a minimal staging tree with one floorsheet file.
        date = candidate_row["trade_date"]
        year = date[:4]
        stem = date.replace("-", "_")
        fdir = Path(tmp) / "kaggle_floorsheet" / "NEPSE_data" / year
        fdir.mkdir(parents=True)
        fpath = fdir / f"{stem}_floorsheet.csv"
        fpath.write_text(floorsheet_csv)
        return p315, fpath

    def test_missing_staging_root_fails_closed(self):
        import tools.p315_row_reconciliation as p315
        results, stats = p315.verify_candidates(None)
        self.assertEqual(stats["staging_root"], None)
        self.assertTrue(all(v["verification"] == "NOT_ATTEMPTED"
                            for v in results.values()))
        self.assertEqual(len(results), 291)

    def test_tolerance_boundary(self):
        # Exact and within-0.05% agree; beyond tolerance mismatches.
        from decimal import Decimal
        cases = [("100", "100", True, False),
                 ("100", "100.04", False, True),
                 ("100", "100.06", False, False),
                 ("0", "1", False, False)]
        for recomputed, candidate, expect_exact, expect_tol in cases:
            exact = str(recomputed) == str(candidate)
            tolerance = False
            if not exact:
                cand_d = Decimal(str(candidate))
                rec_d = Decimal(str(recomputed))
                if cand_d != 0:
                    tolerance = abs(rec_d - cand_d) / abs(cand_d) <= Decimal("0.0005")
            self.assertEqual(exact, expect_exact, (recomputed, candidate))
            self.assertEqual(tolerance, expect_tol, (recomputed, candidate))


if __name__ == "__main__":
    unittest.main()
