#!/usr/bin/env python3
"""Regression tests for agent10_ca_primary_recovery.py and
agent10_ca_relevance_map_v2.py. CI-safe: asserts on committed
artifacts plus synthetic-text unit tests."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load("agent10_ca_primary_recovery")

    def test_deva_bs_to_iso(self):
        self.assertEqual(self.m.deva_bs_to_iso("मिति २०८१।०५।२१"),
                         "2081-05-21")
        self.assertIsNone(self.m.deva_bs_to_iso("no date"))

    def test_invalid_bs_rejected(self):
        self.assertIsNone(self.m.deva_bs_to_iso("२०८१/१३/४०"))
        self.assertIsNone(self.m.deva_bs_to_iso("२०८१/००/१५"))

    def test_stage_classification(self):
        self.assertEqual(self.m.classify_stage(
            "Final Approval Of Merger", "Swikriti patra"),
            "FINAL_MERGER_AGREEMENT")
        self.assertEqual(self.m.classify_stage(
            "MOU agreement", "samajhdari patra"), "MOU")

    def test_ratio_extraction(self):
        pages = {1: "शेयर स्वाप अनुपात १:०.१० अनुसार"}
        rows = self.m.extract_ratios(pages)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pair"], "1:0.10")

    def test_no_ratio_without_keyword(self):
        pages = {1: "कुल १००:५० coughing"}
        self.assertEqual(self.m.extract_ratios(pages), [])


class RecoveryArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = EVID / f"agent10_ca_primary_recovery_{STAMP}.json"
        if not p.exists():
            raise unittest.SkipTest("run recovery tool first")
        cls.d = json.loads(p.read_text())

    def test_document_count(self):
        self.assertEqual(self.d["merger_recovery"]["docs"], 38)

    def test_pdf_integrity_complete(self):
        self.assertEqual(self.d["pdf_integrity"]["checked"], 38)
        self.assertEqual(self.d["pdf_integrity"]["verified"], 38)

    def test_payload_integrity_complete(self):
        pi = self.d["ca_notice_payload_integrity"]
        self.assertEqual(pi["documents"], 252)
        self.assertEqual(pi["verified"], 252)

    def test_fixtures_pass(self):
        self.assertTrue(self.d["bs_ad_fixtures"]["all_pass"])
        self.assertEqual(
            self.d["bs_ad_fixtures"]["upstream_ad_mismatch_count"], 0)

    def test_dates_filled(self):
        mr = self.d["merger_recovery"]
        self.assertEqual(mr["upstream_missing_date_now_filled"], 28)
        self.assertEqual(mr["docs_with_extracted_dates"], 37)

    def test_no_inferred_clearance(self):
        self.assertEqual(self.d["admitted_records"], 0)
        self.assertEqual(self.d["verification_status"],
                         "UNVERIFIED_OCR_REVIEW")

    def test_timeline_join(self):
        tj = self.d["app_ca_timeline_join"]
        self.assertEqual(tj["restricted_symbols"], 70)
        self.assertEqual(tj["events_for_restricted"], 651)


class RelevanceMapV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = EVID / f"agent10_ca667_relevance_map_v2_{STAMP}.json"
        if not p.exists():
            raise unittest.SkipTest("run map v2 tool first")
        cls.d = json.loads(p.read_text())

    def test_counts(self):
        c = self.d["counts"]
        self.assertEqual(c["records"], 667)
        self.assertEqual(c["with_candidate_events"], 156)
        self.assertEqual(c["merger_window_hits"], 0)

    def test_nothing_cleared(self):
        for r in self.d["rows"][:50]:
            self.assertEqual(r["restriction_status"],
                             "REMAINS_RESTRICTED")
            self.assertEqual(r["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
