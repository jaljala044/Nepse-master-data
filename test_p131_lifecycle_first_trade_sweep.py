import csv
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools/p131_lifecycle_first_trade_sweep.py"
spec = importlib.util.spec_from_file_location("p131_sweep", TOOL)
p131 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p131)


def _rec(date="2019-10-01", contracts=None, **kw):
    return {
        "date": date,
        "contracts": contracts if contracts is not None else [
            {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "92.0", "seller": "49.0"},
            {"contract": "2019100101003230", "qty": 5, "rate": 141.0, "amount": 705.0, "row_date": "2019-10-01", "buyer": "10.0", "seller": "42.0"},
        ],
        "seen_rows": 2,
        "nonpositive_rows": 0,
        "malformed_rows": 0,
        **kw,
    }


class TestPureHelpers(unittest.TestCase):
    def test_file_date_underscore_name(self):
        self.assertEqual(p131.file_date(Path("NEPSE_data/2019/2019_10_01_floorsheet.csv")), "2019-10-01")

    def test_file_date_rejects_invalid_calendar_date(self):
        self.assertEqual(p131.file_date(Path("NEPSE_data/2019/2019_02_30_floorsheet.csv")), "")
        self.assertEqual(p131.file_date(Path("NEPSE_data/no_date.csv")), "")

    def test_first_pos_from_pairs(self):
        self.assertEqual(p131.first_pos_from_pairs([("2020-01-01", 0), ("2020-01-02", 5)]), "2020-01-02")
        self.assertEqual(p131.first_pos_from_pairs([("2020-01-01", 0)]), "")

    def test_validate_first_set_pass(self):
        out = p131.validate_first_set(_rec(), "verified_open")
        self.assertTrue(out["validation_pass"])
        self.assertEqual(out["contracts"], 2)
        self.assertEqual(out["volume"], 15)
        self.assertEqual(out["price_min"], 130.0)
        self.assertEqual(out["price_max"], 141.0)
        self.assertEqual(out["broker_identity_status"], "SYNTAX_ONLY_UNVERIFIED")

    def test_validate_first_set_rejects_duplicate_ids_across_files(self):
        rec = _rec(contracts=[
            {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
            {"contract": "2019100101003229", "qty": 5, "rate": 141.0, "amount": 705.0, "row_date": "2019-10-01", "buyer": "3", "seller": "4"},
        ])
        out = p131.validate_first_set(rec, "verified_open")
        self.assertFalse(out["validation_pass"])
        self.assertEqual(out["duplicate_contract_id_rows"], 1)

    def test_validate_first_set_rejects_missing_broker(self):
        rec = _rec(contracts=[
            {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "", "seller": "2"},
        ])
        self.assertFalse(p131.validate_first_set(rec, "verified_open")["validation_pass"])

    def test_validate_first_set_rejects_nonintegral_quantity(self):
        rec = _rec(contracts=[
            {"contract": "2019100101003229", "qty": 10.5, "rate": 130.0, "amount": 1365.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
        ])
        out = p131.validate_first_set(rec, "verified_open")
        self.assertFalse(out["validation_pass"])
        self.assertEqual(out["qty_positive_integral_rows"], 0)

    def test_validate_first_set_rejects_amount_beyond_rounding(self):
        rec = _rec(contracts=[
            {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.02, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
        ])
        out = p131.validate_first_set(rec, "verified_open")
        self.assertFalse(out["validation_pass"])
        self.assertEqual(out["amount_arithmetic_rows"], 0)

    def test_validate_first_set_rejects_nonfinite_rate(self):
        rec = _rec(contracts=[
            {"contract": "2019100101003229", "qty": 10, "rate": "NaN", "amount": 1300.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
        ])
        out = p131.validate_first_set(rec, "verified_open")
        self.assertFalse(out["validation_pass"])
        self.assertEqual(out["rate_positive_finite_rows"], 0)

    def test_broker_code_syntax_only(self):
        self.assertTrue(p131.broker_code_syntax_ok("92.0"))
        self.assertTrue(p131.broker_code_syntax_ok("92"))
        self.assertFalse(p131.broker_code_syntax_ok("92.5"))
        self.assertFalse(p131.broker_code_syntax_ok("0"))
        self.assertFalse(p131.broker_code_syntax_ok("1000"))
        self.assertFalse(p131.broker_code_syntax_ok("abc"))
        self.assertFalse(p131.broker_code_syntax_ok(""))

    def test_broker_identity_requires_effective_dated_evidence(self):
        self.assertFalse(p131.broker_identity_verified("92", "49", "2019-10-01", None))
        verified = {("92", "2019-01-01", "2020-12-31"), ("49", "", "")}
        self.assertTrue(p131.broker_identity_verified("92.0", "49", "2019-10-01", verified))
        self.assertFalse(p131.broker_identity_verified("92", "49", "2021-01-01", verified))

    def test_source_lineage_groups_sharesansar_derived(self):
        self.assertEqual(p131.SOURCE_LINEAGE["srijan"], "sharesansar_lineage")
        self.assertEqual(p131.SOURCE_LINEAGE["zeuton"], "sharesansar_lineage")
        self.assertEqual(p131.SOURCE_LINEAGE["sharesansar"], "sharesansar_lineage")
        self.assertEqual(p131.SOURCE_LINEAGE["menace"], "unverified_lineage")
        self.assertIn("chukul_historydata", p131.KNOWN_INDEPENDENT_LINEAGES)
        self.assertIn("sharehub_nepal", p131.KNOWN_INDEPENDENT_LINEAGES)
        self.assertNotIn("unverified_lineage", p131.KNOWN_INDEPENDENT_LINEAGES)

    def test_credible_earlier_observations_bucket_unresolved(self):
        cal = {"2020-01-01": "verified_open", "2019-12-31": "verified_closed", "2020-01-02": "project_accepted_open"}
        earlier, unresolved = p131.credible_earlier_observations(
            {"chukul": "2020-01-01", "menace": "2019-12-31", "zeuton": "2020-01-02"}, "2020-01-03", cal)
        self.assertEqual(earlier, {"chukul": "2020-01-01"})
        self.assertEqual(unresolved["menace"]["date"], "2019-12-31")
        self.assertEqual(unresolved["zeuton"]["calendar_status"], "project_accepted_open")

    def test_session_denominator_includes_unresolved_dates(self):
        cal = {"2020-01-01": "verified_open", "2020-01-02": "project_accepted_open"}
        verified = ["2020-01-01"]
        denom = p131.session_denominator("2020-01-01", "2020-01-02", verified, cal, {"2020-01-01"})
        self.assertEqual(denom["denominator_sessions"], 2)
        self.assertEqual(denom["unresolved_session_dates"], ["2020-01-02"])
        # floorsheet file date absent from calendar is also unresolved
        denom2 = p131.session_denominator("2020-01-01", "2020-01-03", verified, cal, {"2020-01-01", "2020-01-03"})
        self.assertIn("2020-01-03", denom2["unresolved_session_dates"])

    def test_session_denominator_includes_calendar_conflicts(self):
        cal = {"2020-01-01": "verified_open", "2020-01-02": "calendar_conflict"}
        verified = ["2020-01-01"]
        denom = p131.session_denominator("2020-01-01", "2020-01-02", verified, cal, {"2020-01-01"})
        self.assertEqual(denom["denominator_sessions"], 2)
        self.assertEqual(denom["unresolved_session_dates"], ["2020-01-02"])

    def test_reconcile_session_requires_exact_controls(self):
        from decimal import Decimal
        stats = {"2026-01-02": {"contracts": 100, "volume": Decimal(1000), "turnover": Decimal("50000.004"), "symbols": {"A", "B"}}}
        ctl = {"2026-01-02": {"transactions": Decimal(100), "traded_shares": Decimal(1000), "turnover_npr": Decimal("50000.00"), "securities": Decimal(2), "source": "official_market_summary"}}
        self.assertEqual(p131.reconcile_session("2026-01-02", stats, ctl)[0], "RECONCILED_MATCH")
        # approximate (<=0.5%) but not exact is diagnostic only
        ctl_approx = {"2026-01-02": {"transactions": Decimal(100), "traded_shares": Decimal(1004), "turnover_npr": Decimal("50000.00"), "securities": Decimal(2)}}
        self.assertEqual(p131.reconcile_session("2026-01-02", stats, ctl_approx)[0], "DIAGNOSTIC_APPROXIMATE_MATCH")
        # integer counts must be exact, not approximate
        ctl_bad = {"2026-01-02": {"transactions": Decimal(200), "traded_shares": Decimal(1000), "turnover_npr": Decimal(50000), "securities": Decimal(2)}}
        self.assertEqual(p131.reconcile_session("2026-01-02", stats, ctl_bad)[0], "RECONCILED_MISMATCH")
        self.assertEqual(p131.reconcile_session("2026-01-02", stats, {})[0], "NO_OFFICIAL_CONTROL")
        # header-only session is not a floorsheet session
        self.assertEqual(p131.reconcile_session("2026-01-02", {"2026-01-02": {"contracts": 0, "volume": Decimal(0), "turnover": Decimal(0), "symbols": set()}}, ctl)[0], "NO_FLOORSHEET_SESSION")

    def test_coverage_measurements_require_zero_unresolved(self):
        from decimal import Decimal
        cal = {"2020-01-01": "verified_open", "2020-01-02": "project_accepted_open"}
        verified = ["2020-01-01"]
        fset = {"2020-01-01", "2020-01-02"}
        stats = {d: {"contracts": 10, "volume": Decimal(100), "turnover": Decimal(1000), "symbols": {"A"}} for d in fset}
        cov = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, {})
        self.assertFalse(cov["historical_lifecycle_coverage_complete"])
        self.assertFalse(cov["official_reconciliation_complete"])
        self.assertEqual(cov["unresolved_session_count"], 1)

    def test_coverage_requires_every_session_reconciled_match(self):
        from decimal import Decimal
        cal = {"2020-01-01": "verified_open", "2020-01-02": "verified_open"}
        verified = ["2020-01-01", "2020-01-02"]
        fset = {"2020-01-01", "2020-01-02"}
        stats = {d: {"contracts": 10, "volume": Decimal(100), "turnover": Decimal(1000), "symbols": {"A"}} for d in fset}
        # missing controls block verified completeness
        cov = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, {})
        self.assertFalse(cov["historical_lifecycle_coverage_complete"])
        self.assertFalse(cov["official_reconciliation_complete"])
        # partial controls block completeness
        ctl_partial = {"2020-01-01": {"transactions": Decimal(10), "traded_shares": Decimal(100)}}
        cov_p = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, ctl_partial)
        self.assertFalse(cov_p["historical_lifecycle_coverage_complete"])
        # a mismatch on any window session blocks completeness
        ctl = {"2020-01-01": {"transactions": Decimal(999), "traded_shares": Decimal(100), "turnover_npr": Decimal(1000), "securities": Decimal(1)}}
        cov2 = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, ctl)
        self.assertFalse(cov2["historical_lifecycle_coverage_complete"])
        self.assertEqual(cov2["official_reconciliation_failures"], ["2020-01-01"])
        # every session fully reconciled -> complete
        ctl_full = {
            d: {"transactions": Decimal(10), "traded_shares": Decimal(100), "turnover_npr": Decimal(1000), "securities": Decimal(1)}
            for d in fset
        }
        cov3 = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, ctl_full)
        self.assertTrue(cov3["official_reconciliation_complete"])
        self.assertTrue(cov3["historical_lifecycle_coverage_complete"])

    def test_coverage_rejects_unclean_sessions(self):
        from decimal import Decimal
        cal = {"2020-01-01": "verified_open", "2020-01-02": "verified_open"}
        verified = ["2020-01-01", "2020-01-02"]
        fset = {"2020-01-01", "2020-01-02"}
        ctl_full = {
            d: {"transactions": Decimal(10), "traded_shares": Decimal(100), "turnover_npr": Decimal(1000), "securities": Decimal(1)}
            for d in fset
        }
        clean = {"contracts": 10, "volume": Decimal(100), "turnover": Decimal(1000), "symbols": {"A"}}
        for bad_key in ("bad_files", "short_rows", "malformed_rows", "invalid_rows"):
            stats = {
                "2020-01-01": {**clean, bad_key: 1},
                "2020-01-02": dict(clean),
            }
            cov = p131.coverage_measurements("2020-01-01", "2020-01-02", fset, verified, cal, stats, ctl_full)
            self.assertEqual(cov["valid_contract_coverage"], 1, bad_key)
            self.assertFalse(cov["historical_lifecycle_coverage_complete"], bad_key)

    def test_contract_exception_ledger_clean_set_empty(self):
        rec = _rec(files=[{"path": "NEPSE_data/2019/2019_10_01.csv", "sha256": "x"}])
        self.assertEqual(p131.contract_exception_ledger_rows("SAPDBL", rec), [])

    def test_contract_exception_ledger_flags_each_failure(self):
        rec = _rec(contracts=[
            # duplicate id + amount mismatch + wrong row_date
            {"contract": "2019100101003229", "qty": 10, "rate": 130.0, "amount": 1300.02, "row_date": "2019-10-02", "buyer": "1", "seller": "2"},
            {"contract": "2019100101003229", "qty": 10.5, "rate": 141.0, "amount": 1480.5, "row_date": "2019-10-01", "buyer": "3", "seller": "4"},
            # date-prefix mismatch + bad broker syntax
            {"contract": "2019100201003999", "qty": 5, "rate": 141.0, "amount": 705.0, "row_date": "2019-10-01", "buyer": "abc", "seller": "4"},
        ], files=[{"path": "f.csv", "sha256": "x"}])
        rows = p131.contract_exception_ledger_rows("SAPDBL", rec)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["reasons"], "duplicate_contract_id|amount_arithmetic_mismatch|row_date_mismatch")
        self.assertIn("quantity_not_positive_integral", rows[1]["reasons"])
        self.assertIn("contract_id_date_prefix_mismatch", rows[2]["reasons"])
        self.assertIn("broker_code_syntax_invalid", rows[2]["reasons"])
        self.assertEqual(rows[0]["contract_id_raw"], "2019100101003229")
        self.assertEqual(rows[0]["source_files"], "f.csv")
        # every ledger row implies validation failure
        self.assertFalse(p131.validate_first_set(rec, "verified_open")["validation_pass"])

    def test_contract_exception_ledger_unparseable_id(self):
        rec = _rec(contracts=[
            {"contract": "NOT_A_CONTRACT", "qty": 10, "rate": 130.0, "amount": 1300.0, "row_date": "2019-10-01", "buyer": "1", "seller": "2"},
        ])
        rows = p131.contract_exception_ledger_rows("SAPDBL", rec)
        self.assertEqual(len(rows), 1)
        self.assertIn("contract_id_unparseable", rows[0]["reasons"])


class TestGeneratedEvidence(unittest.TestCase):
    OUT = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30"

    def setUp(self):
        if not (self.OUT / "summary.json").exists():
            self.skipTest("p131 sweep evidence not generated")
        self.summary = json.loads((self.OUT / "summary.json").read_text())
        with open(self.OUT / "symbol_level_first_trade_sweep.csv", newline="") as f:
            self.rows = list(csv.DictReader(f))

    def test_no_admission(self):
        self.assertEqual(self.summary["admitted_records"], 0)
        self.assertTrue(all(r["admitted_records"] == "0" for r in self.rows))

    def test_sapdbl_earliest_observed_not_established(self):
        rec = self.summary["sapdbl_reconciliation"]
        self.assertEqual(rec["earliest_observed_positive_volume_date"], "2019-10-01")
        self.assertEqual(rec["established_first_executed_trade_date"], "")
        self.assertTrue(rec["candidate_not_established"])
        self.assertEqual(rec["lifecycle_evidence_status"], "verified_secondary_notice")
        self.assertFalse(rec["canonical_security_master_changed"])
        sapdbl = next(r for r in self.rows if r["symbol"] == "SAPDBL")
        self.assertEqual(sapdbl["earliest_observed_positive_volume_date"], "2019-10-01")
        self.assertEqual(sapdbl["established_first_executed_trade_date"], "")
        self.assertIn(sapdbl["proposed_first_executed_trade_date"], ("", "2019-10-01"))

    def test_proposals_require_full_eligibility_gates(self):
        for r in self.rows:
            if r["proposed_first_executed_trade_date"]:
                self.assertEqual(r["verified_first_execution_eligible"], "True", r["symbol"])
                self.assertGreaterEqual(int(r["independent_agree_lineage_count"]), 2, r["symbol"])
                self.assertEqual(r["historical_lifecycle_coverage_complete"], "True", r["symbol"])
                self.assertEqual(r["official_session_reconciliation"], "RECONCILED_MATCH", r["symbol"])
                self.assertEqual(r["coverage_unresolved_session_count"], "0", r["symbol"])
                self.assertEqual(r["earlier_independent_observations"], "{}", r["symbol"])
                self.assertEqual(r["earlier_unresolved_observations"], "{}", r["symbol"])
                self.assertEqual(r["contract_validation"], "PASS", r["symbol"])
                self.assertEqual(r["session_status"], "verified_open", r["symbol"])
                for bound in ("classification_trading_start_date", "lifecycle_valid_from"):
                    if r.get(bound):
                        self.assertGreaterEqual(r["proposed_first_executed_trade_date"], r[bound], (r["symbol"], bound))

    def test_no_unverified_or_derived_lineage_counts_as_independent(self):
        for r in self.rows:
            lineages = set(filter(None, r["independent_agree_lineages"].split("|")))
            self.assertFalse(lineages & {"unverified_lineage", "srijan_nepse_data", "menace_unadjusted"}, r["symbol"])
            if r["independent_agree_lineage_count"] not in ("", "0"):
                self.assertTrue(lineages <= p131.KNOWN_INDEPENDENT_LINEAGES, r["symbol"])

    def test_manifests_and_exception_accounting_present(self):
        self.assertIn("exception_accounting", self.summary)
        self.assertTrue((self.OUT / "floorsheet_file_exceptions.csv").exists())
        self.assertTrue((self.OUT / "decision_inputs_manifest.csv").exists())
        with open(self.OUT / "decision_inputs_manifest.csv", newline="") as f:
            inputs = {r["path"]: r for r in csv.DictReader(f)}
        for required in ("security_master/security_master.csv", "calendar/trading_calendar.csv", "evidence/p131_source_lineage_2026-11-30.json"):
            self.assertIn(required, inputs)
            self.assertEqual(inputs[required]["status"], "pinned")
        with open(self.OUT / "independent_source_hash_manifest.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), self.summary["independent_source_files"])
        kinds = {r["source_kind"] for r in rows}
        self.assertTrue({"chukul_historydata", "srijan_daily", "zeuton_nepse_prices", "menace_unadjusted", "sharesansar_history", "sharehub_ltp_cache"} <= kinds)
        self.assertTrue(all(len(r["sha256"]) == 64 for r in rows))
        with open(self.OUT / "source_hash_manifest.csv", newline="") as f:
            floor_rows = list(csv.DictReader(f))
        self.assertEqual(len(floor_rows), self.summary["floorsheet_files"])

    def test_contract_exception_ledger_present_and_bounded(self):
        path = self.OUT / "contract_exception_ledger.csv"
        self.assertTrue(path.exists())
        with open(path, newline="") as f:
            ledger = list(csv.DictReader(f))
        self.assertEqual(len(ledger), int(self.summary["contract_exception_ledger_rows"]))
        fail_symbols = {r["symbol"] for r in self.rows if r["contract_validation"] == "FAIL"}
        self.assertTrue({e["symbol"] for e in ledger} <= fail_symbols)
        for e in ledger:
            self.assertTrue(e["reasons"])
            self.assertTrue(e["contract_id"])
            self.assertIn(e["candidate_date"], {r["earliest_observed_positive_volume_date"] for r in self.rows if r["symbol"] == e["symbol"]})
        reason_counts = self.summary["contract_exception_reason_counts"]
        for reason, n in reason_counts.items():
            self.assertEqual(sum(1 for e in ledger if reason in e["reasons"].split("|")), n)


if __name__ == "__main__":
    unittest.main()
