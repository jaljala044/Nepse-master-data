"""P170 identity certification tests — resolver states, classification,
request consolidation, Agent-8 rejection paths."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p170 = _load_mod("p170_ic",
                 ROOT / "tools" / "p170_identity_certification.py")

EVID = ROOT / "evidence"


def _load(name):
    return json.loads((EVID / name).read_text())


class TestHardenedResolver(unittest.TestCase):
    def test_missing_identity_symbols_blocked(self):
        pred = _load("p169_predecessor_investigation_2026-12-02.json")
        for r in pred["records"]:
            if r.get("status") == "malformed_symbol_in_agent1_artifact":
                continue
            d = p170.certified_resolve(ROOT, symbol=r["symbol"],
                                       trade_date="2018-06-15")
            self.assertIn(d["decision"],
                          ("BLOCKED", "AMBIGUOUS", "IDENTITY_RESOLVED"))
            # missing identities must never claim eligibility
            if r.get("status") == "no_evidence_anywhere" or \
                    r.get("status") == "floorsheet_traded_predecessor_candidate":
                self.assertNotEqual(d["decision"],
                                    "HISTORICAL_ELIGIBILITY_VERIFIED")

    def test_nimb_boundary(self):
        pre = p170.certified_resolve(ROOT, symbol="NIMB",
                                     trade_date="2018-06-15")
        self.assertEqual(pre["decision"], "BLOCKED")
        post = p170.certified_resolve(ROOT, symbol="NIMB",
                                      trade_date="2023-03-01")
        self.assertIn(post["decision"],
                      ("IDENTITY_RESOLVED", "EFFECTIVE_DATE_UNKNOWN",
                       "HISTORICAL_ELIGIBILITY_VERIFIED", "SUSPENDED",
                       "DELISTED"))

    def test_malformed_trade_date_blocked(self):
        d = p170.certified_resolve(ROOT, symbol="NABIL", trade_date="15-06-2018")
        self.assertEqual(d["decision"], "BLOCKED")
        self.assertIn(d["errors"][0],
                      ("malformed_trade_date", "invalid_calendar_date"))

    def test_identity_resolution_never_sufficient(self):
        # no trade_date -> IDENTITY_RESOLVED at best, never VERIFIED
        d = p170.certified_resolve(ROOT, symbol="NABIL")
        self.assertNotEqual(d["decision"],
                            "HISTORICAL_ELIGIBILITY_VERIFIED")

    def test_unknown_symbol_blocked(self):
        d = p170.certified_resolve(ROOT, symbol="ZZZZZ",
                                   trade_date="2018-06-15")
        self.assertEqual(d["decision"], "BLOCKED")


class TestFinalClassification(unittest.TestCase):
    def test_zero_unclassified(self):
        cls = _load("p170_instrument_classification_2026-12-02.json")
        self.assertEqual(cls["remaining_unclassified"], 0)
        self.assertEqual(cls["newly_classified_p170"], 25)
        counts = cls["counts"]
        self.assertEqual(sum(counts.values()), 952)

    def test_no_suffix_only_classification(self):
        cls = _load("p170_instrument_classification_2026-12-02.json")
        for r in cls["records"]:
            if r.get("resolved_in") == "p170":
                self.assertIn("nepse_security_name_authoritative",
                              r["class_basis"])


class TestReviewPackages(unittest.TestCase):
    def test_dedup_and_pending(self):
        pkg = _load("p170_consolidated_review_packages_2026-12-02.json")
        self.assertEqual(pkg["inputs"]["p165"], 30)
        self.assertEqual(pkg["inputs"]["p168"], 118)
        self.assertEqual(pkg["inputs"]["p169"], 118)
        self.assertEqual(pkg["unique_requests"], 148)
        self.assertEqual(pkg["duplicate_request_ids"], 118)
        for p in pkg["packages"]:
            self.assertEqual(p["review_state"],
                             "PENDING_INDEPENDENT_REVIEW")


class TestAgent8Integration(unittest.TestCase):
    def test_all_cases_blocked(self):
        a8 = _load("p170_agent8_integration_2026-12-02.json")
        self.assertEqual(len(a8["cases"]), 3)
        for c in a8["cases"]:
            self.assertEqual(c["state"], "BLOCKED_APPROVAL")
            self.assertGreater(c["checked"], 0)
            self.assertEqual(c["approved"], 0)


class TestG5Reassessment(unittest.TestCase):
    def test_coverage_improves(self):
        g5 = _load("p170_g5_reassessment_2026-12-02.json")
        self.assertGreater(g5["symbols_now_identity_covered"], 281)
        self.assertLess(g5["symbols_still_uncovered"],
                        g5["agent7_unique_symbols_seen"])
        self.assertEqual(g5["admitted_records"], 0)


class TestOCRExtraction(unittest.TestCase):
    def test_candidates_not_confirmed(self):
        ocr = _load("p170_notice_ocr_extraction_2026-12-02.json")
        self.assertEqual(ocr["confirmed_lifecycle_events"], 0)
        self.assertGreaterEqual(ocr["documents_processed"], 20)
        for d in ocr["documents"]:
            self.assertIn("source_sha256", d)


if __name__ == "__main__":
    unittest.main()
