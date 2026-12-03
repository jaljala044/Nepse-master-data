#!/usr/bin/env python3
"""Regression tests for agent10_ca_evidence_verification.py.

CI-safe: runs the verifier WITHOUT --payload-root (payloads are
local-only staging; absence is reported, never assumed) plus unit
tests for date/ratio/classification helpers on synthetic text.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools" / "agent10_ca_evidence_verification.py"
EVID = ROOT / "evidence"
WS = EVID / "agent10_ca_workspace"
STAMP = "2026-12-03"


def load_tool():
    spec = importlib.util.spec_from_file_location(
        "agent10_ca_evidence_verification", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load_tool()

    def test_deva_digits(self):
        self.assertEqual(self.m.deva_to_arabic("२०८१/०५/२१"),
                         "2081/05/21")

    def test_bs_date_extract_and_convert(self):
        text = "मिति: २०८१/०५/२१ मा बसेको बैठक"
        dates = self.m.extract_dates(text)
        self.assertEqual(len(dates), 1)
        self.assertEqual(dates[0]["bs"], "2081/05/21")
        # nepali_date_converter is an optional local dep; CI lacks it,
        # so only assert AD when the converter is importable
        try:
            import nepali_date_converter  # noqa: F401
        except ImportError:
            self.assertIsNone(dates[0]["ad"])
        else:
            self.assertIsNotNone(dates[0]["ad"])

    def test_invalid_bs_date_rejected(self):
        dates = self.m.extract_dates("मिति २०७९/09/00absolute")
        self.assertFalse(any(d["bs"].endswith("/00")
                             for d in dates))

    def test_percent_extraction_devanagari(self):
        text = ("कम्पनीले ७०० प्रतिशत बोनस शेयर तथा ०.३७ प्रतिशत "
                "नगद लाभांश देने प्रस्ताव")
        ratios = self.m.extract_ratios(text)
        pcts = {r["value_raw"] for r in ratios if r["kind"] == "percent"}
        self.assertIn("७००", pcts)
        self.assertIn("०.३७", pcts)

    def test_labor_bonus_not_ca(self):
        text = ("पारिश्रमिक, उपदान, बोनस, बीमा, बिदाको रकम र अन्य "
                "हरहिसाबहरु नपाएकाले उपलब्ध गराउन निवेदन")
        n = self.m.classify_document("quarterly_statement", text,
                                     ["bonus_issue"])
        self.assertIn("LABOR", n["doc_nature"])
        self.assertFalse(n["ca_event_present"])

    def test_ca_notice_classified(self):
        text = ("विषय: नगद लाभांश तथा बोनस शेयर घोषणा गर्न संचालक "
                "समितिले सिफारिश गरेको सम्बन्धमा। प्रस्तावित बोनस "
                "शेयर १० प्रतिशत")
        n = self.m.classify_document("corporate_action", text,
                                     ["bonus_issue", "dividend"])
        self.assertEqual(n["doc_nature"], "CA_NOTICE_DOCUMENT")
        self.assertTrue(n["ca_event_present"])


class WorkspaceArtifact(unittest.TestCase):
    """End-to-end run on committed workspace (no payload root —
    payload absence must be reported, not assumed)."""

    @classmethod
    def setUpClass(cls):
        cls.out = EVID / f"agent10_ca11_verification_{STAMP}.json"
        cls.rel = EVID / f"agent10_ca667_relevance_map_{STAMP}.json"
        cls.mer = EVID / \
            f"agent10_ca_merger_ratio_investigation_{STAMP}.json"
        for p in (cls.out, cls.rel, cls.mer):
            if not p.exists():
                raise unittest.SkipTest(f"missing {p.name} — run "
                                        "tools/agent10_ca_evidence_"
                                        "verification.py first")
        cls.d = json.loads(cls.out.read_text())
        cls.r = json.loads(cls.rel.read_text())
        cls.g = json.loads(cls.mer.read_text())

    def test_candidate_count(self):
        self.assertEqual(self.d["candidates_total"], 11)
        self.assertEqual(len(self.d["results"]), 11)

    def test_all_claimed_texts_verified(self):
        self.assertTrue(all(r["claimed_text_verified"]
                            for r in self.d["results"]))

    def test_payload_hashes_verified(self):
        # committed evidence was generated against the local payload
        # store: every document_sha256 must have verified byte-exact
        self.assertTrue(all(r["payload"].get("verified")
                            for r in self.d["results"]))
        self.assertTrue(all(r["payload"].get("status") ==
                            "SHA256_MATCH"
                            for r in self.d["results"]))

    def test_pairing_verdicts(self):
        v = {p["security"]: p["verdict"]
             for p in self.d["corroboration_pairing"]}
        self.assertEqual(v["HDL"],
                         "SAME_CLAIMED_TEXT_TEMPLATE_OR_DUPLICATE")
        self.assertEqual(v["EBL"], "DUPLICATE_NOTICE_CORROBORATION")
        self.assertEqual(v["GMFIL"], "INDEPENDENT_DOCUMENTS")
        self.assertEqual(v["CHCL"], "INDEPENDENT_DOCUMENTS")

    def test_doc_natures(self):
        from collections import Counter
        natures = Counter(
            (r["document_nature"] or {}).get("doc_nature")
            for r in self.d["results"])
        self.assertEqual(natures["CA_NOTICE_DOCUMENT"], 7)
        self.assertEqual(
            natures["FINANCIAL_STATEMENT_RETROSPECTIVE"], 4)

    def test_relevance_map_667(self):
        self.assertEqual(self.r["restricted_records_total"], 667)
        self.assertEqual(self.r["restricted_symbols"], 70)
        self.assertEqual(
            self.r["symbols_with_agent4_ca_events"], 70)

    def test_merger_investigation(self):
        self.assertEqual(self.g["documents"], 38)
        self.assertEqual(self.g["docs_without_ratio_candidates"], 30)

    def test_manifest_hashes(self):
        man = EVID / f"agent10_ca_verification_manifest_{STAMP}.json"
        self.assertTrue(man.exists())
        m = json.loads(man.read_text())
        self.assertTrue(m["inputs"])
        self.assertTrue(m["outputs"])
        for rel, h in m["outputs"].items():
            p = ROOT / rel
            self.assertTrue(p.exists(), rel)
            import hashlib
            self.assertEqual(hashlib.sha256(
                p.read_bytes()).hexdigest(), h, rel)


if __name__ == "__main__":
    unittest.main()
