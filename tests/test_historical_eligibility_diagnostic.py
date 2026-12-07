import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.historical_gap_audit.eligibility_diagnostic import diagnose


def base_ledger():
    return [{
        "symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
        "identity": "VERIFIED", "lifecycle": "VERIFIED", "session": "VERIFIED",
        "source_bytes": "VERIFIED", "source_provenance": "VERIFIED",
        "price_basis": "RAW_UNADJUSTED", "ca_clearance": "VERIFIED",
        "point_in_time": "VERIFIED", "admission_authority": "VERIFIED",
        "raw_price_eligible": "VERIFIED", "raw_price_authenticated": "VERIFIED",
        "adjusted_series_eligible": "NOT_APPLICABLE", "eligible": "BLOCKED",
    }]


def complete_blockers(status="PASS"):
    return [
        {"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
         "gate": gate, "status": status, "blocker_code": "NONE" if status == "PASS" else "EVIDENCE_MISSING"}
        for gate in ("CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES")
    ]


class EligibilityDiagnosticTests(unittest.TestCase):
    def test_complete_evidence_is_candidate_not_admission(self):
        ledger = base_ledger()
        sidecar = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02", "turnover": "100"}]
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "VERIFIED", "sidecar_sha256": "abc"}]
        rows, summary = diagnose(ledger, sidecar, overlay, complete_blockers(), "abc")
        self.assertEqual(rows[0]["recovery_cohort"], "ALL_DIAGNOSTIC_GATES_CLEAR_REQUIRES_INDEPENDENT_REVIEW")
        self.assertEqual(rows[0]["admission_status_before"], "BLOCKED")
        self.assertEqual(rows[0]["admission_status_after"], "BLOCKED")
        self.assertFalse(summary["admission_status_mutated"])
        self.assertEqual(summary["admitted_records"], 0)

    def test_missing_corporate_action_pit_and_adjusted_rows_fail_closed(self):
        rows, _ = diagnose(base_ledger(), [], [], [], "unused")
        blockers = rows[0]["blockers"]
        self.assertIn("CORPORATE_ACTION:REGISTER_ROW_MISSING", blockers)
        self.assertIn("PIT:REGISTER_ROW_MISSING", blockers)
        self.assertIn("ADJUSTED_SERIES:REGISTER_ROW_MISSING", blockers)

    def test_blocked_gate_is_retained_per_record(self):
        b = complete_blockers()
        b[0]["status"] = "BLOCKED"
        b[0]["blocker_code"] = "CA_TERMS_UNVERIFIED"
        rows, _ = diagnose(base_ledger(), [], [], b)
        self.assertIn("CORPORATE_ACTION:CA_TERMS_UNVERIFIED", rows[0]["blockers"])

    def test_sidecar_hash_mismatch_is_a_blocker(self):
        sidecar = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02", "turnover": "100"}]
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "VERIFIED", "sidecar_sha256": "wrong"}]
        rows, _ = diagnose(base_ledger(), sidecar, overlay, complete_blockers(), "expected")
        self.assertIn("TURNOVER:SIDECAR_HASH_MISMATCH", rows[0]["blockers"])

    def test_duplicate_ledger_identity_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate canonical ledger identity"):
            diagnose(base_ledger() * 2, [], [], complete_blockers())

    def test_duplicate_sidecar_identity_rejected(self):
        sidecar = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02"},
                   {"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02"}]
        with self.assertRaisesRegex(ValueError, "duplicate turnover sidecar key"):
            diagnose(base_ledger(), sidecar, [], complete_blockers())

    def test_key_incomplete_rejected(self):
        row = base_ledger()[0]
        row["security_id"] = ""
        with self.assertRaisesRegex(ValueError, "incomplete record identity"):
            diagnose([row], [], [], [])

    def test_external_register_must_have_complete_gate_coverage(self):
        rows, summary = diagnose(base_ledger(), [], [], complete_blockers()[:2])
        self.assertIn("ADJUSTED_SERIES:REGISTER_ROW_MISSING", rows[0]["blockers"])
        self.assertEqual(summary["turnover_overlap_counts"]["missing_external_gate_rows"], 1)


if __name__ == "__main__":
    unittest.main()
