#!/usr/bin/env python3
"""Adversarial regression tests for the P0-CA certification register.

Validates cohort reconciliation denominators, identity verification,
date-class separation, conflict accounting and fail-closed semantics.
"""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p0ca_certification_register as reg  # noqa: E402

EVID = ROOT / "evidence"
REG = EVID / "p0ca_certification_candidate_register_2026-12-06.json"
MAP = EVID / "p0ca_ledger_ca_mapping_2026-12-06.csv"


class TestRegisterArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(REG.read_text())
        cls.cohort = cls.d["cohort_entries"]

    def test_denominators(self):
        cr = self.d["cohort_reconciliation"]
        self.assertEqual(cr["cohort_keys"], 667)
        self.assertEqual(cr["event_entries"], 901)
        self.assertEqual(cr["ledger_matched_keys"], 471)
        self.assertEqual(cr["ledger_unmatched_keys"], 196)
        self.assertEqual(cr["record_tiers"],
                         {"PARTIALLY_CORROBORATED_EVENT": 464,
                          "VERIFIED_DISTRIBUTION_EVENT": 155,
                          "ZERO_DISTRIBUTION_EVENT": 48})

    def test_all_identities_verified(self):
        for c in self.cohort:
            self.assertEqual(c["identity"]["status"], "VERIFIED",
                             c["symbol"])

    def test_no_fabricated_dates(self):
        # approval must be unverified everywhere; ex/effective must
        # never carry a concrete value
        for c in self.cohort:
            for e in c["events"]:
                self.assertEqual(
                    e["dates"]["approval_date"]["status"],
                    "UNVERIFIED_NO_STRUCTURED_EVIDENCE")
                self.assertIsNone(
                    e["dates"]["approval_date"]["value"])
                self.assertIsNone(
                    e["dates"]["ex_effective_date"]["value"])
                self.assertIn(
                    e["dates"]["ex_effective_date"]["status"],
                    ("MENTIONED_UNVERIFIED", "NOT_MENTIONED"))

    def test_announcement_always_evidenced(self):
        for c in self.cohort:
            for e in c["events"]:
                self.assertEqual(
                    e["dates"]["announcement_date"]["status"],
                    "STRUCTURED_EVIDENCED")
                self.assertTrue(
                    e["dates"]["announcement_date"]["value"])

    def test_unmatched_are_missing_equity_not_identity_defect(self):
        cr = self.d["cohort_reconciliation"]
        self.assertEqual(len(cr["unmatched_symbols"]), 24)
        # every unmatched symbol must be a verified EQUITY in master
        master = {r["symbol"]: r for r in csv.DictReader(open(
            EVID / "g12_effective_dated_security_master_2026-12-04.csv",
            newline=""))}
        for s in cr["unmatched_symbols"]:
            self.assertEqual(master[s]["instrument_class"], "EQUITY")
            self.assertEqual(master[s]["lifecycle_class"],
                             "LISTED_ACTIVE_EVIDENCED")

    def test_input_hashes_pinned(self):
        inp = self.d["inputs"]
        self.assertEqual(
            inp["clearance_json"]["sha256"],
            "83e7db07df8c6a03566e1fae6f4b6d5a93deae9f9e7afb2805cb656c5dc89250")
        self.assertEqual(
            inp["ledger_csv"]["sha256_expected"],
            "cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31")
        self.assertEqual(
            inp["ledger_csv"]["sha256_observed"],
            inp["ledger_csv"]["sha256_expected"])

    def test_blockers_preserved(self):
        self.assertTrue(self.d["admitted_records"] == 0)
        self.assertTrue(any("DECLARED_UNATTESTED" in b
                            for b in self.d["blockers_preserved"]))

    def test_event_entry_count(self):
        n = sum(c["n_events"] for c in self.cohort)
        self.assertEqual(n, 901)


class TestMappingCsv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(MAP, newline="") as f:
            cls.rows = list(csv.DictReader(f))

    def test_row_count(self):
        self.assertEqual(len(self.rows), 211311)

    def test_cohort_rows_marked(self):
        cohort = [r for r in self.rows
                  if r["ca_candidate_status"].startswith("CA_COHORT_")]
        self.assertEqual(len(cohort), 471)
        non = [r for r in self.rows
               if r["ca_candidate_status"] ==
               "NO_DETECTED_CA_EVENT_IN_WINDOW"]
        self.assertEqual(len(non), 211311 - 471)

    def test_no_row_eligible(self):
        self.assertTrue(all(r["eligible"] == "BLOCKED"
                            for r in self.rows))
        self.assertTrue(all(r["ca_clearance"] == "UNVERIFIED"
                            for r in self.rows))

    def test_no_detected_is_not_clearance(self):
        # non-cohort rows must not claim any clearance upgrade
        for r in self.rows[:5000]:
            if r["ca_candidate_status"] == \
                    "NO_DETECTED_CA_EVENT_IN_WINDOW":
                self.assertEqual(r["ca_clearance"], "UNVERIFIED")
                self.assertEqual(r["cohort_n_events"], "")


class TestUnitSemantics(unittest.TestCase):
    """Adversarial checks on the register's pure functions."""

    def test_date_block_separates_classes(self):
        e = {"added_date": "2026-01-01", "effective_mentioned": False,
             "book_close_mentioned": False, "documents": []}
        b = reg.event_date_block(e, None)
        self.assertEqual(b["announcement_date"]["status"],
                         "STRUCTURED_EVIDENCED")
        self.assertEqual(b["approval_date"]["status"],
                         "UNVERIFIED_NO_STRUCTURED_EVIDENCE")
        self.assertEqual(b["ex_effective_date"]["status"],
                         "NOT_MENTIONED")
        self.assertEqual(b["agm_date"]["status"], "NOT_EVIDENCED")

    def test_date_block_never_promotes_proposed(self):
        tl = {"dates": {"agm_date": {"iso": "2026-05-01"},
                        "book_close_date": {"iso": "2026-04-20"}}}
        e = {"added_date": "2026-01-01"}
        b = reg.event_date_block(e, tl)
        self.assertEqual(b["agm_date"]["status"],
                         "PROPOSED_DATE_DECLARED_UNATTESTED")
        self.assertNotIn("VERIFIED", b["agm_date"]["status"])

    def test_distribution_classifies_components(self):
        e = {"kind": "dividend",
             "amounts": '{"dividends_notice.cashDividend": 10.0,'
                        ' "dividends_notice.bonusShare": 5.0}'}
        self.assertIn("CASH_DIVIDEND", reg.distribution_class(e))
        self.assertIn("BONUS_SHARE", reg.distribution_class(e))
        self.assertIn("DIVIDEND_DECLARATION",
                      reg.distribution_class(e))

    def test_basis_conflict_flags_unverified_unit(self):
        e = {"unit_verification":
             '{"bonusShare": {"value": 5.0, "unit": "unverified",'
             ' "direct_pct_match": false, "x100_match": false}}'}
        conf, ok = reg.basis_conflicts(e)
        self.assertEqual(len(conf), 1)
        self.assertEqual(conf[0]["field"], "bonusShare")
        self.assertEqual(ok, [])

    def test_basis_resolved_only_on_direct_pct_match(self):
        e = {"unit_verification":
             '{"cashDividend": {"value": 10.0, "unit": "percent",'
             ' "direct_pct_match": true}}'}
        conf, ok = reg.basis_conflicts(e)
        self.assertEqual(conf, [])
        self.assertEqual(ok, ["cashDividend"])

    def test_mixed_event_detection(self):
        # a record whose events span dividend+agm must be flagged
        mixed = [c for c in
                 json.loads(REG.read_text())["cohort_entries"]
                 if c["mixed_event_kinds"]]
        self.assertGreater(len(mixed), 0)
        for c in mixed:
            self.assertTrue(c["mixed_event_kinds"])
            self.assertGreater(len(c["distribution_classes"]), 1)


if __name__ == "__main__":
    unittest.main()
