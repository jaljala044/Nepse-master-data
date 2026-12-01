"""P306 regression tests: field-level eligibility for P301 OHLCV conflicts."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
STAMP = "2026-12-01"
LEDGER = EV / f"p306_field_level_eligibility_{STAMP}.csv"
LEDGER_JSON = EV / f"p306_field_level_eligibility_{STAMP}.json"
PKG_CSV = EV / f"p306_consensus_review_package_{STAMP}.csv"
PKG_JSON = EV / f"p306_consensus_review_package_{STAMP}.json"
ADJ = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"

OHLCV = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]


def rows():
    with open(LEDGER, newline="") as f:
        return list(csv.DictReader(f))


class TestP306FieldLevelEligibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all_rows = rows()
        cls.export = json.loads(LEDGER_JSON.read_text())
        cls.pkg = json.loads(PKG_JSON.read_text())["candidates"]
        with open(ADJ, newline="") as f:
            cls.adj = list(csv.DictReader(f))

    def test_ledger_covers_every_gap_field(self):
        self.assertEqual(len(self.adj), 1352)
        self.assertEqual(len(self.all_rows), 1352 * len(OHLCV))
        gap_ids = {r["gap_id"] for r in self.adj}
        self.assertEqual(len({r["gap_id"] for r in self.all_rows}), 1352)
        for gid in list(gap_ids)[:50]:
            fields = {r["field"] for r in self.all_rows if r["gap_id"] == gid}
            self.assertEqual(fields, set(OHLCV))

    def test_open_close_never_eligible_without_chronology(self):
        for r in self.all_rows:
            if r["field"] in ("open", "close"):
                self.assertTrue(
                    r["eligibility"].startswith("HOLD"),
                    f'{r["gap_id"]} {r["field"]} -> {r["eligibility"]}')
                self.assertEqual(r["chronology_status"], "FILE_ORDER_ONLY")

    def test_order_independent_fields_have_supported_statuses(self):
        allowed = {"ELIGIBLE_RESEARCH_SINGLE_SOURCE",
                   "ELIGIBLE_RESEARCH_RECONCILED",
                   "ELIGIBLE_RESEARCH_SECONDARY_CONSENSUS",
                   "ELIGIBLE_RESEARCH_CONDITIONAL_DUPLICATE_POLICY",
                   "HOLD_CONFLICT_UNRESOLVED", "HOLD_DEPENDENT_ON_VOLUME"}
        for r in self.all_rows:
            if r["field"] in ("high", "low", "volume", "turnover", "txn_count"):
                self.assertIn(r["eligibility"], allowed,
                              f'{r["gap_id"]} {r["field"]}')

    def test_consensus_rows_carry_proposed_values(self):
        cons = [r for r in self.all_rows
                if r["eligibility"] == "ELIGIBLE_RESEARCH_SECONDARY_CONSENSUS"]
        self.assertTrue(cons)
        for r in cons:
            self.assertTrue(r["proposed_value"], r["gap_id"])
            self.assertIn("consensus", r["evidence_quality"])
            self.assertIn("not official", r["restrictions"])

    def test_duplicate_policy_marks_volume_turnover_txncount(self):
        cond = [r for r in self.all_rows
                if r["eligibility"]
                == "ELIGIBLE_RESEARCH_CONDITIONAL_DUPLICATE_POLICY"]
        self.assertTrue(cond)
        for r in cond:
            self.assertIn(r["field"], ("volume", "turnover", "txn_count"))
            self.assertIn("dedup", r["restrictions"])

    def test_partial_eligibility_cannot_satisfy_complete_record(self):
        # Every gap record must retain at least one HOLD field: no record may
        # become fully eligible while open/close chronology is unresolved.
        per_gap = {}
        for r in self.all_rows:
            per_gap.setdefault(r["gap_id"], []).append(r)
        for gid, rs in per_gap.items():
            held = [r for r in rs if r["eligibility"].startswith("HOLD")]
            self.assertTrue(held, f"{gid} unexpectedly fully eligible")
            self.assertTrue(any(r["field"] in ("open", "close") for r in held))

    def test_export_machine_readable_and_fail_closed(self):
        self.assertEqual(self.export["gap_records"], 1352)
        self.assertEqual(self.export["admitted_records"], 0)
        self.assertFalse(self.export["production_activation"])
        self.assertFalse(self.export["backtest_eligibility"])
        self.assertFalse(self.export["training_eligibility"])
        self.assertIn("RELEASE_GATE", self.export["authorization"])
        self.assertIn("NOT_ELIGIBLE", self.export["broker_field_eligibility"])
        for g in self.export["per_gap"]:
            self.assertTrue(g["held_fields"], g["gap_id"])

    def test_consensus_package_covers_all_14_gap_candidates(self):
        target = {r["gap_id"] for r in self.adj
                  if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"}
        self.assertEqual(len(target), 14)
        packaged = {p["gap_id"] for p in self.pkg
                    if p["gap_level_disposition"]
                    == "INDEPENDENT_SECONDARY_CONSENSUS"}
        self.assertEqual(packaged, target)
        for p in self.pkg:
            self.assertTrue(p["rejection_conditions"])
            self.assertIn(str(p["admitted_records"]), ("0", "0.0"))
            self.assertTrue(p["source_lineage"])
            self.assertTrue(p["adjustment_basis"])

    def test_all_rows_fail_closed(self):
        for r in self.all_rows:
            self.assertEqual(r["admitted_records"], "0")
            self.assertEqual(r["independently_verified"], "false")
            self.assertIn("RELEASE_GATE", r["authorization"])


if __name__ == "__main__":
    unittest.main()
