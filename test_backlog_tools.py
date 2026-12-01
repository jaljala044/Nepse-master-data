"""Regression checks for the P2-remainder backlog tooling outputs."""
import csv
import hashlib
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"


def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


class AtoFieldResolutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((ROOT / f"evidence/ato_field_resolution_{STAMP}.json").read_text())
        cls.data = rows(ROOT / f"evidence/ato_field_resolution_{STAMP}.csv")

    def test_covers_full_ledger(self):
        self.assertEqual(self.summary["rows"], 1329)
        self.assertEqual(len(self.data), 1329)

    def test_never_releases(self):
        self.assertEqual(self.summary["release_allowed_true"], 0)
        self.assertEqual(self.summary["admitted_records"], 0)
        for r in self.data:
            self.assertEqual(r["release_allowed"], "False")

    def test_classifications_known(self):
        allowed = {"REVIEW_REQUIRED", "PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED",
                   "NONOPEN_OR_RANGE_CONFLICT", "VALID_ATO_OPEN_CANDIDATE",
                   "VALID_NO_ATO_MATCH_FALLBACK_CANDIDATE", "CLASSIFIER_ERROR"}
        for r in self.data:
            self.assertIn(r["classification"], allowed)


class RepeatPairAdjudicationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((ROOT / f"evidence/repeat_pair_adjudication_{STAMP}.json").read_text())
        cls.data = rows(ROOT / f"evidence/repeat_pair_adjudication_{STAMP}.csv")

    def test_covers_full_inventory(self):
        self.assertEqual(self.summary["pairs_rows"], 196784)
        self.assertEqual(len(self.data), 196784)

    def test_review_only(self):
        self.assertEqual(self.summary["admitted_records"], 0)
        for r in self.data[:500]:
            self.assertIn(r["verdict"], {
                "SUSPECT_PREVIOUS_NON_SESSION", "SUSPECT_CURRENT_NON_SESSION",
                "BOTH_NON_SESSION_REVIEW", "CALENDAR_COVERAGE_GAP_REVIEW",
                "UNRESOLVED_REVIEW"})

    def test_verdict_counts_match_summary(self):
        from collections import Counter
        counts = Counter(r["verdict"] for r in self.data)
        self.assertEqual(dict(counts), self.summary["verdicts"])


class ReleaseGateRequestTest(unittest.TestCase):
    def test_request_binds_current_tier_report(self):
        req = json.loads((ROOT / f"evidence/release_gate_request_{STAMP}.json").read_text())
        tiers_path = ROOT / f"evidence/exception_admission_tiers_{STAMP}.json"
        self.assertEqual(req["tier_report_sha256"],
                         hashlib.sha256(tiers_path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
