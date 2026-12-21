#!/usr/bin/env python3
"""P171 tests — row-level scan outcomes, unresolved register, frozen
manifest, consumer assertions, JPG OCR artifacts."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"


def _load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p171 = _load_mod("p171_ii",
                 ROOT / "tools" / "p171_identity_integration.py")
p170 = _load_mod("p170_ic",
                 ROOT / "tools" / "p170_identity_certification.py")


def art(name):
    return json.loads((EVID / name).read_text())


class TestRowLevelScan(unittest.TestCase):
    def test_full_coverage_accounting(self):
        s = art("p171_row_level_scan_2026-12-02.json")
        self.assertEqual(s["rows_checked"], 577042)
        total = sum(s["row_outcomes"].values())
        self.assertEqual(total, 577042)
        g = s["g5_reassessment"]
        self.assertEqual(g["rows_now_identity_resolved"] +
                         g["rows_still_uncovered"],
                         g["baseline_violations"])
        self.assertEqual(g["baseline_violations"], 180066)

    def test_no_verified_without_dates(self):
        s = art("p171_row_level_scan_2026-12-02.json")
        self.assertEqual(s["eligibility_verified_rows"], 0)

    def test_non_equity_separated(self):
        s = art("p171_row_level_scan_2026-12-02.json")
        self.assertGreater(s["non_equity_rows"], 0)
        for k in s["row_outcomes"]:
            if k.startswith("NON_EQUITY"):
                self.assertTrue(k.endswith(
                    ("EFFECTIVE_DATE_UNKNOWN", "DELISTED_CANDIDATE",
                     "SUSPENDED_CANDIDATE", "PRE_LISTING",
                     "VERIFIED_ELIGIBLE")))


class TestUnresolvedRegister(unittest.TestCase):
    def test_causes_classified(self):
        u = art("p171_unresolved_symbol_register_2026-12-02.json")
        self.assertEqual(u["unresolved_count"], 65)
        self.assertIn("predecessor_instrument_agent4",
                      u["cause_counts"])
        self.assertEqual(u["cause_counts"]["predecessor_instrument_agent4"],
                         21)
        for r in u["register"]:
            self.assertNotIn("invented", r["cause"])


class TestFrozenManifest(unittest.TestCase):
    def test_148_requests_pinned(self):
        m = art("p171_frozen_review_manifest_2026-12-02.json")
        self.assertEqual(m["request_count"], 148)
        self.assertEqual(len(m["artifact_sha256"]), 4)
        for r in m["requests"]:
            self.assertEqual(r["review_state"],
                             "PENDING_INDEPENDENT_REVIEW")
            self.assertIn("evidence_limitations", r)


class TestConsumerAssertions(unittest.TestCase):
    def test_all_pass(self):
        t = art("p171_consumer_tests_2026-12-02.json")
        self.assertTrue(t["all_pass"])
        self.assertEqual(len(t["checks"]), 5)

    def test_invalid_calendar_date_blocked(self):
        d = p170.certified_resolve(ROOT, symbol="NABIL",
                                   trade_date="2018-13-40")
        self.assertEqual(d["decision"], "BLOCKED")
        self.assertIn("invalid_calendar_date", d["errors"])


class TestJpgOcr(unittest.TestCase):
    def test_four_images_processed(self):
        d = EVID / "p171_jpg_ocr"
        results = list(d.glob("*/ocr_result.json"))
        self.assertEqual(len(results), 4)
        for r in results:
            j = json.loads(r.read_text())
            self.assertIn("source_sha256", j)
            self.assertGreater(j["width_px"], 0)

    def test_malformed_pdfs_documented(self):
        for name in ("notice_1104_2531cdcf11b2c2da03699f21febef544",
                     "notice_1105_469438503e6568cb9fd8225e07864a16"):
            p = EVID / "p168_incremental/raw/nepse_notice_pdfs" / \
                f"{name}.pdf"
            self.assertTrue(p.read_bytes().startswith(b"Unable to load"))


class TestLifecycleDependencies(unittest.TestCase):
    def test_four_consumers(self):
        dep = art("p171_lifecycle_dependencies_2026-12-02.json")
        self.assertEqual(len(dep["dependencies"]), 4)
        for d in dep["dependencies"]:
            self.assertIn("current", d)
            self.assertIn("need", d)


if __name__ == "__main__":
    unittest.main()
