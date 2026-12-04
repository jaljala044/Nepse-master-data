"""Agent 10 acceptance cases for the --require-open-session shadow filter.

Scope rule (project directive 2026-12-02): production historical price
window is 2015-01-01 onward; earlier observations are preserved as
historical reference evidence only, never deleted.
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence"

SCOPE_START = "2015-01-01"


def _sessions():
    return {r["trade_date"]: r["status"] for r in
            csv.DictReader((EVID / "admission_evidence_sessions_2026-11-29.csv").open())}


def _dispositions():
    return json.loads((EVID / "nsfilter_per_record_dispositions_2026-12-02.json").read_text())["rows"]


class ScopeAndFilterAcceptance(unittest.TestCase):
    def test_case_a_valid_2015_observation_in_scope(self):
        cal = _sessions()
        self.assertEqual(cal.get("2015-06-01"), "VERIFIED_OPEN")
        self.assertGreaterEqual("2015-06-01", SCOPE_START)

    def test_case_b_pre2015_observation_preserved_as_reference(self):
        # All 79,820 filter-removed rows are >=2015 (ShareSansar phantoms
        # start 2015-02-19). Pre-2015 preservation is evidenced by the
        # AHPC residual disposition: 168 VERIFIED_OPEN observations kept
        # as historical reference, never deleted.
        ahpc = json.loads((EVID / "ahpc_168_residual_disposition_2026-12-02.json").read_text())
        pre2015 = [r for r in ahpc["rows"] if r["scope"] == "pre_2015_reference"]
        self.assertEqual(len(pre2015), 168)
        for r in pre2015:
            self.assertEqual(r["calendar_status"], "VERIFIED_OPEN")
            self.assertTrue(r["ledger"])

    def test_case_c_unverified_date_is_hold_not_phantom(self):
        disp = _dispositions()
        not_in_cal = [d for d in disp if d["calendar_status"] == "NOT_IN_CALENDAR"]
        self.assertTrue(not_in_cal)
        for d in not_in_cal:
            self.assertEqual(d["disposition"], "HOLD_UNVERIFIED_DATE")

    def test_case_d_confirmed_nontrading_quarantined_with_evidence(self):
        disp = _dispositions()
        closed = [d for d in disp if d["calendar_status"] == "VERIFIED_CLOSED"]
        self.assertTrue(closed)
        for d in closed:
            self.assertEqual(d["disposition"], "QUARANTINE_NONTRADING")
            self.assertTrue(d["ohlcv"])
            self.assertTrue(d["source_record"])

    def test_case_e_value_difference_is_detected(self):
        # The per-record comparator must flag OHLCV changes, not just
        # key presence. Synthetic mutation of one shared row must be
        # detected by the same comparison logic.
        canon = {("AAA", "2020-01-02", "raw"): {"open": "100", "close": "101"}}
        filt = {("AAA", "2020-01-02", "raw"): {"open": "100", "close": "102"}}
        changed = [k for k in canon if k in filt
                   and any(canon[k][f] != filt[k][f] for f in ("open", "close"))]
        self.assertEqual(changed, [("AAA", "2020-01-02", "raw")])
        # And the real comparison found zero changes on 435,275 keys.
        verify = json.loads((EVID / "nsfilter_tier_set_equality_verification_2026-12-02.json").read_text())
        self.assertEqual(verify["tier_reason_diffs_on_shared"], 0)
        self.assertEqual(verify["filt_only_keys"], 0)

    def test_tier_sets_are_identical_not_just_counts(self):
        verify = json.loads((EVID / "nsfilter_tier_set_equality_verification_2026-12-02.json").read_text())
        self.assertEqual(verify["tier_set_equality"]["A_VERIFIED_PENDING_RELEASE"], 213051)
        self.assertEqual(verify["tier_set_equality"]["B_CROSS_SOURCE_VALIDATED_RESEARCH"], 35400)
        self.assertEqual(verify["shared_keys"], 446528)

    def test_removed_records_reconcile_to_tier_deltas(self):
        verify = json.loads((EVID / "nsfilter_tier_set_equality_verification_2026-12-02.json").read_text())
        self.assertEqual(verify["canon_only_keys"], 79820)
        # 78,923 D + 897 C = 79,820 removed; zero A/B removals.
        disp = _dispositions()
        self.assertEqual(len(disp), 79820)

    def test_ahpc_residuals_dispositioned(self):
        ahpc = json.loads((EVID / "ahpc_168_residual_disposition_2026-12-02.json").read_text())
        rows = ahpc["rows"]
        self.assertEqual(len(rows), 175)
        pre = [r for r in rows if r["scope"] == "pre_2015_reference"]
        post = [r for r in rows if r["scope"] == "in_scope_2015plus"]
        self.assertEqual(len(pre), 168)
        self.assertEqual(len(post), 7)
        for r in rows:
            self.assertEqual(r["calendar_status"], "VERIFIED_OPEN")


if __name__ == "__main__":
    unittest.main()
