"""Integrity checks for Tier B cross-source validation and the official
field-resolution artifact."""
import csv
import glob
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"
TIER_B = "B_CROSS_SOURCE_VALIDATED_RESEARCH"


def rows(path):
    return list(csv.DictReader(io.StringIO(Path(path).read_text(encoding="utf-8-sig"))))


class TierBIntegrityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        key_files = [f"evidence/cross_source_history_keys_{STAMP}.csv",
                     f"evidence/official_archive_history_keys_{STAMP}.csv"]
        cls.keys = set()
        for f in key_files:
            p = ROOT / f
            if p.is_file():
                cls.keys |= {(r["symbol"], r["date"]) for r in rows(p)}
        cls.b_rows = []
        for p in glob.glob(str(ROOT / f"evidence/admission_tier_assignments_*_{STAMP}.csv")):
            for r in rows(p):
                if r["tier"] == TIER_B:
                    cls.b_rows.append(r)

    def test_tier_b_rows_are_cross_source_validated(self):
        # Every Tier B row must sit on an exact cross-source agreement
        # key (Chukul<->ShareSansar history keys or official<->archive
        # agreement keys); otherwise the tier claim is unsupported.
        self.assertTrue(self.b_rows)
        for r in self.b_rows:
            self.assertIn((r["symbol"], r["trade_date"]), self.keys,
                          f"Tier B without cross-source key: {r['symbol']} {r['trade_date']}")

    def test_tier_b_rows_are_not_quarantined_sets(self):
        for r in self.b_rows:
            self.assertNotEqual(r["candidate_set"], "exception_ledger")


class OfficialFieldResolutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads(
            (ROOT / f"evidence/nepse_official_field_resolution_{STAMP}.json").read_text())
        cls.data = rows(ROOT / f"evidence/nepse_official_field_resolution_{STAMP}.csv")

    def test_covered_keys_all_resolved(self):
        covered = [r for r in self.data if r.get("open_verdict")]
        self.assertEqual(len(covered), self.summary["keys_with_official_row"])
        for r in covered:
            self.assertEqual(r["key_verdict"], "OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH")
            self.assertEqual(r["open_verdict"], "MATCH_PREV_CLOSE")
            self.assertEqual(r["high_verdict"], "MATCH_OFFICIAL")
            self.assertEqual(r["low_verdict"], "MATCH_OFFICIAL")
            self.assertEqual(r["close_verdict"], "MATCH_OFFICIAL")

    def test_review_only(self):
        self.assertEqual(self.summary["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
