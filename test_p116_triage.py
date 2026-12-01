"""Regression checks for the P116 lifecycle review-candidate triage."""
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRIAGE = ROOT / "evidence/p116_review_candidate_triage_2026-11-29.json"
SWEEP = ROOT / "evidence/pr469_external_lifecycle_sweep_2026-11-29.json"


class P116TriageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.triage = json.loads(TRIAGE.read_text())
        cls.sweep = json.loads(SWEEP.read_text())

    def test_scope_matches_sweep_review_candidates(self):
        sweep_symbols = {c["symbol"] for c in self.sweep["review_candidates"]}
        triage_symbols = {s["symbol"] for s in self.triage["symbols"]}
        self.assertEqual(len(self.triage["symbols"]), 22)
        self.assertEqual(triage_symbols, sweep_symbols)

    def test_classification_counts(self):
        counts = Counter(s["classification"] for s in self.triage["symbols"])
        self.assertEqual(counts["LONG_DORMANCY_OR_COVERAGE_BOUNDARY"], 17)
        self.assertEqual(counts["MODERATE_GAP_REVIEW"], 2)
        self.assertEqual(counts["CANDIDATE_PREDATES_LISTING_DATE"], 2)
        self.assertEqual(counts["TICKER_REUSE_SUSPECTED_CHUKUL_DISSENT"], 1)

    def test_no_promotions(self):
        for s in self.triage["symbols"]:
            self.assertIn(s["admission"], ("HOLD_REQUIRES_UPSTREAM_REVIEW", "HOLD_REQUIRES_UPSTREAM_REGISTER_REVIEW"), s["symbol"])
            self.assertEqual(s["session_status"], "verified_open", s["symbol"])

    def test_flagged_inconsistencies(self):
        by = {s["symbol"]: s for s in self.triage["symbols"]}
        self.assertEqual(by["NIMB"]["classification"], "TICKER_REUSE_SUSPECTED_CHUKUL_DISSENT")
        self.assertEqual(by["GBIME"]["classification"], "CANDIDATE_PREDATES_LISTING_DATE")
        self.assertLess(by["GBIME"]["listing_gap_days"], 0)
        self.assertEqual(by["SANIMA"]["classification"], "CANDIDATE_PREDATES_LISTING_DATE")
        self.assertLess(by["SANIMA"]["listing_gap_days"], 0)
        self.assertEqual(by["MPFL"]["classification"], "MODERATE_GAP_REVIEW")
        self.assertEqual(by["NMFBS"]["classification"], "MODERATE_GAP_REVIEW")


if __name__ == "__main__":
    unittest.main()
