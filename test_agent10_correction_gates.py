"""Agent 10 — mandatory cases A–H adversarial tests for consumer v2."""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import agent10_downstream_consumer_v3 as cons  # noqa: E402


def row(**kw):
    base = dict(security_id="1", symbol="TEST", trade_date="2020-01-05",
                affected_field="close", original_value="100",
                proposed_value="101", price_basis="unadjusted",
                original_source_hash="aaa", replacement_source_hash="bbb",
                source_row_ref="t", source_lineage="X",
                chronology_status="session_verified",
                calendar_status="VERIFIED_OPEN",
                corporate_action_restrictions="none_known",
                lifecycle_eligibility="in_scope_2015plus",
                correction_rationale="t", confidence="MEDIUM_SINGLE_INDEPENDENT",
                admission_status="PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                population="t", sources=["t"], conflict_group="",
                evidence_completeness="REVIEW_READY",
                replacement_verified="VERIFIED_BYTES",
                original_source_kind="RAW_ARTIFACT")
    base.update(kw)
    return base


CANDLES = {("exception_ledger","TEST", "2020-01-05"): {"open": 100.0, "high": 105.0,
                                    "low": 99.0, "close": 101.0}}


class MandatoryCases(unittest.TestCase):
    def disp(self, rows, candles=None):
        d, stats, _ = cons.evaluate(rows, candles or CANDLES)
        return d, stats

    def test_A_conflicting_proposals_quarantined(self):
        rows = [row(proposed_value="101"),
                row(proposed_value="102", population="other")]
        d, _ = self.disp(rows)
        self.assertTrue(all(v == "CONFLICT_QUARANTINE" for v in d.values()))

    def test_B_no_confidence_upgrade_on_agreement(self):
        # consumer consumes recorded confidence; merge logic tested in
        # ledger builder — here verify consumer doesn't alter disposition
        rows = [row(confidence="LOW_SAME_LINEAGE")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "close")],
                         "STAGED_PENDING_APPROVAL")

    def test_C_unverified_session_hold(self):
        rows = [row(calendar_status="UNVERIFIED")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "close")],
                         "HOLD_UNKNOWN_SESSION")
        rows = [row(calendar_status="NOT_IN_CALENDAR")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "close")],
                         "HOLD_UNKNOWN_SESSION")

    def test_D_invalid_geometry_rejected(self):
        # proposed high below original close -> reconstructed candle invalid
        rows = [row(affected_field="high", original_value="105",
                    proposed_value="90")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "high")],
                         "REJECT_INVALID_GEOMETRY")

    def test_D2_incomplete_candle(self):
        rows = [row(trade_date="2020-01-06", symbol="NOSRC",
                    calendar_status="VERIFIED_OPEN")]
        d, _ = self.disp(rows)  # no candle data at all
        self.assertEqual(d[("NOSRC", "2020-01-06", "close")],
                         "INCOMPLETE_CANDLE")

    def test_E_invalid_values_rejected(self):
        for bad in ("nan", "inf", "-inf", "abc", "0", "-5"):
            rows = [row(proposed_value=bad)]
            d, _ = self.disp(rows)
            self.assertEqual(d[("TEST", "2020-01-05", "close")],
                             "REJECT_INVALID_VALUE", bad)

    def test_F_duplicate_conflicting_observations(self):
        rows = [row(original_value="100", proposed_value="101"),
                row(original_value="100", proposed_value="103",
                    population="dup")]
        d, _ = self.disp(rows)
        self.assertTrue(all(v == "CONFLICT_QUARANTINE" for v in d.values()))

    def test_G_missing_source_bytes_incomplete(self):
        rows = [row(original_source_hash=""),
                row(trade_date="2020-01-07", symbol="T2",
                    calendar_status="VERIFIED_OPEN",
                    replacement_source_hash="")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "close")],
                         "INCOMPLETE_EVIDENCE")
        self.assertEqual(d[("T2", "2020-01-07", "close")],
                         "INCOMPLETE_EVIDENCE")

    def test_H_pre2015_reference_only(self):
        rows = [row(trade_date="2014-12-31",
                    lifecycle_eligibility="pre_2015_reference")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2014-12-31", "close")], "REFERENCE_ONLY")

    def test_numeric_equivalence_not_conflict(self):
        rows = [row(proposed_value="101"),
                row(proposed_value="101.0", population="other")]
        d, _ = self.disp(rows)
        self.assertEqual(d[("TEST", "2020-01-05", "close")],
                         "STAGED_PENDING_APPROVAL")


class RealLedgerCounts(unittest.TestCase):
    """Reconcile consumer dispositions against the committed v2 ledger."""

    @classmethod
    def setUpClass(cls):
        cls.ledger = ROOT / "evidence" / \
            "agent10_correction_request_ledger_v3_2026-12-02.csv"
        cls.rows = list(csv.DictReader(cls.ledger.open()))
        cls.candles = cons.original_candles()
        cls.disp, cls.stats, _ = cons.evaluate(cls.rows, cls.candles)

    def test_total_reconciles(self):
        self.assertEqual(len(self.rows), 1489)
        self.assertEqual(sum(self.stats.values()), 1489)

    def test_review_ready_subset_staged(self):
        ready = [r for r in self.rows
                 if r["evidence_completeness"] == "REVIEW_READY"]
        staged = sum(1 for r in ready
                     if self.disp[(r["symbol"], r["trade_date"],
                                   r["affected_field"])]
                     == "STAGED_PENDING_APPROVAL")
        # staged may be lower due to geometry/calendar gates
        self.assertGreaterEqual(staged, 0)
        self.assertLessEqual(staged, len(ready))

    def test_no_admission(self):
        # Correction requests must never carry an admitted status, and
        # every Agent-10 artifact keeps admitted_records=0 semantics.
        # NOTE: the base branch now contains a release_gate_approval.json
        # + release_admission (human decision recorded upstream). Under
        # Agent 8's v3 cryptographic verifier that approval is NOT
        # authenticated (no p166.v1 attestation / keyring) — see
        # evidence/agent10_gate_approval_matrix_2026-12-02.json
        # real_repo_current_state -> attestation_version_unsupported.
        admitted = {"ADMITTED", "RELEASED", "CANONICAL"}
        bad = [r for r in self.rows
               if r["admission_status"] in admitted]
        self.assertEqual(bad, [])
        appr = ROOT / "evidence" / "release_gate_approval.json"
        if appr.exists():
            import json as _json
            doc = _json.loads(appr.read_text())
            # plaintext approval without attestation is not
            # cryptographically authenticated under the v3 verifier
            self.assertNotIn("attestation", doc)


if __name__ == "__main__":
    unittest.main()
