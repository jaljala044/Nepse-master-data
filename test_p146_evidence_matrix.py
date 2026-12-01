#!/usr/bin/env python3
"""P146 regression tests: evidence-readiness matrix integrity.

Guards: admitted_records=0, status enum, cohort split, no date inference,
conflict preservation, coverage-gap precedence, sparse/re-listed flagging.
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MATRIX = ROOT / "evidence" / "p146_primary_evidence_matrix_2026-12-01.json"
REQUESTS = ROOT / "evidence" / "p146_primary_evidence_request_matrix_2026-12-01.csv"
MANIFEST = ROOT / "evidence" / "p146_source_manifest_2026-12-01.json"
SWEEP = ROOT / "evidence" / "p131_lifecycle_first_trade_sweep_2026-11-30" / "symbol_level_first_trade_sweep.csv"

VALID_STATUSES = {
    "VERIFIED_PRIMARY", "PARTIAL_PRIMARY", "SECONDARY_ONLY",
    "COVERAGE_GAP", "NO_EVIDENCE",
}
FORBIDDEN_INFERENCE_FIELDS = {
    "proposed_first_executed_trade_date", "lifecycle_valid_from",
    "effective_date", "promoted", "admitted",
}


def _matrix():
    return json.loads(MATRIX.read_text())


class TestCommittedMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = _matrix()
        cls.symbols = cls.data["symbols"]

    def test_admitted_records_zero(self):
        self.assertEqual(self.data["admitted_records"], 0)
        for row in self.symbols:
            self.assertEqual(row["admitted_records"], 0, row["symbol"])

    def test_status_enum_and_counts(self):
        counts = {s: 0 for s in VALID_STATUSES}
        for row in self.symbols:
            self.assertIn(row["status"], VALID_STATUSES, row["symbol"])
            counts[row["status"]] += 1
        self.assertEqual(counts, self.data["status_counts"])
        self.assertEqual(sum(counts.values()), 77)

    def test_cohort_split_62_15(self):
        cohorts = {}
        for row in self.symbols:
            cohorts.setdefault(row["cohort"], set()).add(row["symbol"])
        self.assertEqual(len(cohorts["scanner_unverified_62"]), 62)
        self.assertEqual(len(cohorts["masterdata_only_15"]), 15)
        self.assertFalse(cohorts["scanner_unverified_62"] & cohorts["masterdata_only_15"])

    def test_no_duplicate_symbols(self):
        names = [r["symbol"] for r in self.symbols]
        self.assertEqual(len(names), len(set(names)))

    def test_no_date_inference_fields(self):
        for row in self.symbols:
            bad = FORBIDDEN_INFERENCE_FIELDS & set(row)
            self.assertFalse(bad, f"{row['symbol']} carries inferred field {bad}")

    def test_identity_boundary_cases_flagged(self):
        flagged = {r["symbol"] for r in self.symbols if r["identity_boundary_case"]}
        self.assertEqual(len(flagged), 8)
        for sym in flagged:
            row = next(r for r in self.symbols if r["symbol"] == sym)
            self.assertEqual(
                row["isin_change_evidence"], "NOT_AVAILABLE_SINGLE_SNAPSHOT")

    def test_conflicts_preserved_not_resolved(self):
        for row in self.symbols:
            self.assertIn("conflicts", row)
            for c in row["conflicts"]:
                self.assertIn("sweep", c)
                self.assertIn("classification", c)

    def test_coverage_gap_rows_require_primary_archive(self):
        for row in self.symbols:
            if row["status"] == "COVERAGE_GAP":
                self.assertEqual(row["tier"], "PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE")
                req = " ".join(row["required_primary_evidence"])
                self.assertIn("Pre-2012", req)
                self.assertIn("Do NOT infer", req)

    def test_sparse_relisted_flags_include_nabil_nicl(self):
        sparse = {r["symbol"] for r in self.symbols if r["sparse_or_relisted_review"]}
        self.assertIn("NABIL", sparse)
        self.assertIn("NICL", sparse)

    def test_requests_csv_covers_all_symbols(self):
        with REQUESTS.open(newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 77)
        self.assertEqual({r["symbol"] for r in rows},
                         {r["symbol"] for r in self.symbols})
        for r in rows:
            self.assertIn(r["status"], VALID_STATUSES)

    def test_manifest_hashes_present(self):
        man = json.loads(MANIFEST.read_text())
        self.assertEqual(man["admitted_records"], 0)
        self.assertGreaterEqual(len(man["inputs"]), 4)
        for entry in man["inputs"] + man["outputs"]:
            self.assertEqual(len(entry["sha256"]), 64, entry["path"])
        self.assertTrue(man["unavailable_primary_sources"])


class TestClassifierSynthetic(unittest.TestCase):
    """Pure-function checks on tools/p146_primary_evidence_matrix.classify."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "p146", ROOT / "tools" / "p146_primary_evidence_matrix.py")
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def _cls(self, **kw):
        base = {"id": 1, "symbol": "X", "isin": "NPE000A00000",
                "listingDate": "2000-01-01",
                "tradingStartDate": "2010-01-01T00:00:00",
                "capitalGainBaseDate": "2001-01-01"}
        base.update(kw)
        return base

    def _sweep(self, **kw):
        base = {"tier": "EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW",
                "exchange_reported_trading_start_date": "2010-01-01",
                "official_listing_date": "2000-01-01",
                "earliest_independent_first_date": "2010-01-01",
                "independent_agree_count": "2",
                "independent_agree_lineages": "chukul_historydata|srijan_lineage",
                "coverage_era": "X"}
        base.update(kw)
        return base

    def test_verified_primary_requires_all_criteria(self):
        rec = self.mod.classify("X", self._sweep(), self._cls(), {}, [])
        self.assertEqual(rec["status"], "VERIFIED_PRIMARY")
        # Missing independent lineage -> downgrade
        rec2 = self.mod.classify("X", self._sweep(
            independent_agree_lineages="sharesansar_lineage"), self._cls(), {}, [])
        self.assertEqual(rec2["status"], "PARTIAL_PRIMARY")
        # Date mismatch -> no verified
        rec3 = self.mod.classify("X", self._sweep(
            earliest_independent_first_date="2010-01-02"), self._cls(), {}, [])
        self.assertEqual(rec3["status"], "PARTIAL_PRIMARY")

    def test_coverage_gap_precedence(self):
        rec = self.mod.classify("X", self._sweep(
            tier="PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE"), self._cls(), {}, [])
        self.assertEqual(rec["status"], "COVERAGE_GAP")

    def test_no_evidence_and_secondary_only(self):
        rec = self.mod.classify("X", None, None, {}, [])
        self.assertEqual(rec["status"], "NO_EVIDENCE")
        rec2 = self.mod.classify("X", self._sweep(
            earliest_independent_first_date=None, independent_agree_count="0",
            independent_agree_lineages=""), None, {}, [])
        self.assertEqual(rec2["status"], "SECONDARY_ONLY")

    def test_conflicting_dates_preserved(self):
        rec = self.mod.classify("X", self._sweep(
            exchange_reported_trading_start_date="2010-01-02"), self._cls(), {}, [])
        fields = {c["field"] for c in rec["conflicts"]}
        self.assertIn("trading_start_date", fields)
        # Original values preserved, not overwritten
        self.assertEqual(rec["exchange_reported_trading_start_date"], "2010-01-02")

    def test_isin_change_requires_history(self):
        rec = self.mod.classify("X", self._sweep(), self._cls(), {}, [])
        self.assertEqual(rec["isin_change_evidence"], "NOT_AVAILABLE_SINGLE_SNAPSHOT")
        rec2 = self.mod.classify("Y", self._sweep(), None, {}, [])
        self.assertEqual(rec2["isin_change_evidence"], "NO_CLASSIFICATION_ROW")

    def test_sparse_flag_on_relist_gap(self):
        rec = self.mod.classify("X", self._sweep(), self._cls(
            listingDate="1985-11-24"), {}, [])
        self.assertTrue(rec["sparse_or_relisted_review"])


if __name__ == "__main__":
    unittest.main()
