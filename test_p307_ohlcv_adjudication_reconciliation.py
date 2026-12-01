"""P307 regression tests — P272/P301 adjudication reconciliation."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p307_ohlcv_adjudication_reconciliation as m  # noqa: E402

EV = ROOT / "evidence"
LEDGER = EV / "p307_ohlcv_adjudication_reconciliation_2026-12-01.csv"
LEDGER_JSON = EV / "p307_ohlcv_adjudication_reconciliation_2026-12-01.json"
AUDIT = EV / "p307_consensus_candidate_audit_2026-12-01.csv"


def _gap(gid="P266-OHV-2015-01-01-X", cls="price_mismatch",
         fields=("open",)):
    return {"gap_id": gid, "trade_date": "2015-01-01", "symbol": "X",
            "conflict_class": cls, "fields_list": list(fields)}


def _p301(disp="CHRONOLOGY_UNRESOLVED", fv=None, **kw):
    r = {"p269_disposition": disp, "chronology_basis": "kaggle_file_order",
         "ca_basis": "UNRESOLVED_NO_EXDATE_EVIDENCE",
         "identity_master_present": "True",
         "field_verdicts": json.dumps(fv or [])}
    r.update(kw)
    return r


def _p272(disp="SOURCE_VALUE_DIFFERENCE", fv=None):
    return {"disposition": disp, "reason": "x",
            "field_verdicts": json.dumps(fv or [])}


class TestReconciledDisposition(unittest.TestCase):
    def test_close_semantics_wins_first(self):
        g = _gap(cls="close_semantics_difference", fields=("close",))
        d = m.reconciled_disposition(g, _p272(), _p301(), None)
        self.assertEqual(d, "CLOSE_SEMANTICS_UNRESOLVED")

    def test_open_close_is_chronology(self):
        g = _gap(fields=("open", "volume"))
        d = m.reconciled_disposition(g, _p272(), _p301(), None)
        self.assertEqual(d, "CHRONOLOGY_UNRESOLVED")

    def test_consensus_pass_becomes_review(self):
        g = _gap(cls="volume_mismatch", fields=("volume",))
        audit = {"passed": True}
        d = m.reconciled_disposition(
            g, _p272(), _p301("INDEPENDENT_SECONDARY_CONSENSUS"), audit)
        self.assertEqual(d, "SECONDARY_CONSENSUS_REVIEW")

    def test_consensus_fail_flagged(self):
        g = _gap(cls="volume_mismatch", fields=("volume",))
        d = m.reconciled_disposition(
            g, _p272(), _p301("INDEPENDENT_SECONDARY_CONSENSUS"),
            {"passed": False})
        self.assertEqual(d, "CONSENSUS_AUDIT_FAILED")

    def test_volume_only_conflict(self):
        g = _gap(cls="volume_mismatch", fields=("volume", "turnover"))
        d = m.reconciled_disposition(
            g, _p272("VOLUME_OR_TURNOVER_CONFLICT"),
            _p301("SOURCE_CONFLICT_UNRESOLVED"), None)
        self.assertEqual(d, "VOLUME_OR_TURNOVER_CONFLICT")

    def test_other_order_independent_is_value_difference(self):
        g = _gap(cls="price_mismatch", fields=("high",))
        d = m.reconciled_disposition(
            g, _p272(), _p301("SOURCE_CONFLICT_UNRESOLVED"), None)
        self.assertEqual(d, "SOURCE_VALUE_DIFFERENCE")


class TestConsensusAudit(unittest.TestCase):
    """Adversarial checks on the 14-candidate audit function."""

    def _inputs(self, recon_v="10", ctrl_v="10", sr_v="10",
                fields=("volume",), p301_verdict="SECONDARY_CONSENSUS_"
                "CHUKUL_SRIJAN", p272_vals=("10", "10", "10")):
        g = _gap(cls="volume_mismatch", fields=fields)
        fv301 = [{"field": f, "verdict": p301_verdict,
                  "detail": f"recon={recon_v}|control={ctrl_v}"
                            f"|srijan={sr_v}"} for f in fields]
        fv272 = [{"field": f, "verdict": "DIFFERS",
                  "recon_value": p272_vals[0],
                  "control_value": p272_vals[1],
                  "srijan_value": p272_vals[2]} for f in fields]
        p301 = _p301("INDEPENDENT_SECONDARY_CONSENSUS", fv301)
        p272 = _p272("VOLUME_OR_TURNOVER_CONFLICT", fv272)
        recon = {"first_rate": "1", "last_rate": "2", "high": "3",
                 "low": "4", "volume": recon_v, "turnover": "5"}
        ctrl = {"volume": ctrl_v, "turnover": "5", "high": "3",
                "low": "4", "open": "1", "close": "2"}
        sr = {"volume": sr_v, "turnover": "5", "high": "3", "low": "4",
              "open": "1", "close": "2"}
        return g, p301, p272, recon, ctrl, sr

    def test_genuine_two_lineage_consensus_passes(self):
        g, a, b, r, c, s = self._inputs(recon_v="10", ctrl_v="8",
                                        sr_v="8",
                                        p272_vals=("10", "8", "8"))
        passed, checks, notes, _ = m.audit_consensus_candidate(
            g, a, b, r, c, s)
        self.assertTrue(passed, notes)

    def test_three_way_disagree_fails(self):
        g, a, b, r, c, s = self._inputs(recon_v="10", ctrl_v="8",
                                        sr_v="9")
        passed, checks, _, _ = m.audit_consensus_candidate(
            g, a, b, r, c, s)
        self.assertFalse(passed)
        self.assertFalse(checks["all_fields_supported"])

    def test_open_field_fails_order_independence(self):
        g, a, b, r, c, s = self._inputs(fields=("open",))
        # give open values that "agree" to isolate the chronology check
        r["first_rate"] = "5"
        passed, checks, _, _ = m.audit_consensus_candidate(
            g, a, b, r, c, s)
        self.assertFalse(passed)
        self.assertFalse(checks["order_independent_fields"])

    def test_missing_srijan_fails(self):
        g, a, b, r, c, s = self._inputs()
        passed, checks, _, _ = m.audit_consensus_candidate(
            g, a, b, r, c, None)
        self.assertFalse(passed)

    def test_p272_value_drift_fails(self):
        g, a, b, r, c, s = self._inputs(recon_v="10", ctrl_v="8",
                                        sr_v="8",
                                        p272_vals=("11", "8", "8"))
        passed, checks, _, frows = m.audit_consensus_candidate(
            g, a, b, r, c, s)
        self.assertFalse(passed)
        self.assertFalse(frows[0]["p272_values_match"])

    def test_shared_lineage_detected(self):
        # if the only agreeing pair shared a lineage label it must fail;
        # simulate by making recon==control agree while srijan differs
        # and monkeypatching lineage labels to collide
        g, a, b, r, c, s = self._inputs(recon_v="10", ctrl_v="10",
                                        sr_v="9")
        orig = dict(m.LINEAGE)
        try:
            m.LINEAGE["control"] = "floorsheet_tape"  # force collision
            passed, checks, _, _ = m.audit_consensus_candidate(
                g, a, b, r, c, s)
        finally:
            m.LINEAGE.update(orig)
        # recon==control agree but now share lineage -> no distinct pair
        self.assertFalse(checks["distinct_lineage_pair"])
        self.assertFalse(passed)


class TestLedgerArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(LEDGER.open(newline="")))
        cls.summary = json.loads(LEDGER_JSON.read_text())["summary"]
        cls.audits = list(csv.DictReader(AUDIT.open(newline="")))

    def test_denominator_1352_unique(self):
        self.assertEqual(len(self.rows), 1352)
        ids = [r["gap_id"] for r in self.rows]
        self.assertEqual(len(set(ids)), 1352)
        self.assertTrue(all(i.startswith("P266-OHV-") for i in ids))

    def test_exact_p266_coverage(self):
        gaps = {r["gap_id"] for r in csv.DictReader(
            (EV / "p266_gap_inventory_2015_2016_2026-12-01.csv")
            .open(newline=""))
            if r["category"] == "OHLCV_RECONCILIATION_CONFLICT"}
        self.assertEqual({r["gap_id"] for r in self.rows}, gaps)

    def test_bijective_coverage_flag(self):
        self.assertTrue(self.summary["bijective_coverage"])
        c = self.summary["coverage"]
        for k in ("p272_missing", "p272_extra", "p301_missing",
                  "p301_extra"):
            self.assertEqual(c[k], [], k)

    def test_dispositions_valid_and_exclusive(self):
        counts = {}
        for r in self.rows:
            self.assertIn(r["reconciled_disposition"],
                          m.RECON_DISPOSITIONS)
            counts[r["reconciled_disposition"]] = counts.get(
                r["reconciled_disposition"], 0) + 1
        self.assertEqual(counts, self.summary["totals"]
                         ["by_reconciled_disposition"])
        self.assertEqual(sum(counts.values()), 1352)

    def test_consensus_audit_covers_all_14(self):
        cons = {r["gap_id"] for r in csv.DictReader(
            (EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv")
            .open(newline=""))
            if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"}
        self.assertEqual(len(cons), 14)
        self.assertEqual({a["gap_id"] for a in self.audits}, cons)
        self.assertTrue(all(a["audit_passed"] == "True"
                            for a in self.audits))

    def test_no_admission_or_promotion(self):
        self.assertEqual(self.summary["admitted_records"], 0)
        self.assertFalse(self.summary["production_activation"])
        for r in self.rows:
            self.assertEqual(r["admitted_records"], "0")

    def test_cross_tab_conserved(self):
        xt = self.summary["cross_tab_p272_p301_reconciled"]
        self.assertEqual(sum(x["count"] for x in xt), 1352)

    def test_prior_ledgers_untouched(self):
        # originals preserved: P272/P301 CSVs still parse to 1352 rows
        for name in ("p272_ohlcv_conflict_adjudication_2026-12-01.csv",
                     "p301_ohlcv_conflict_adjudication_2026-12-01.csv"):
            n = sum(1 for _ in csv.DictReader(
                (EV / name).open(newline="")))
            self.assertEqual(n, 1352, name)


if __name__ == "__main__":
    unittest.main()
