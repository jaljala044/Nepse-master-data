"""Agent-4 P153: CDSC depth + NEPSE notice-auth artifact consistency."""
import csv
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CDSC = ROOT / "evidence/captures/cdsc_2026-12-01"
FINDINGS = ROOT / "evidence/agent4_cdsc_depth_and_notice_auth_2026-12-01.json"
MATRIX = ROOT / "evidence/official_source_coverage_matrix_77_2026-12-01.csv"


class CdscCaptureIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((CDSC / "manifest.json").read_text())

    def test_manifest_covers_all_captured_pages(self):
        pages = self.manifest["pages"]
        self.assertGreaterEqual(len(pages), 12)
        for stem, meta in pages.items():
            raw = (CDSC / meta["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["sha256"])
            self.assertEqual(len(raw), meta["bytes"])
            self.assertIn(meta["http_status"], (200, 302))  # /pressrelease 302s to /Home/pressrelease
            self.assertTrue(meta["url"].startswith("https://cdsc.com.np"))

    def test_circulars_page_parses_rows_and_pdf_links(self):
        html = (CDSC / "x_circulars.html").read_text(encoding="utf-8", errors="replace")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
        pdfs = set(re.findall(r"https://cdsc\.com\.np/downloads_files/[^\"']+\.pdf", html))
        self.assertGreaterEqual(len(rows) - 1, 30)   # header + ~33 items
        self.assertGreaterEqual(len(pdfs), 30)
        # all circulars are operational/procedural — spot-check titles
        self.assertIn("transaction fee", html.lower())
        self.assertIn("demat", html.lower())

    def test_rta_page_contains_lifecycle_relevant_procedure_circulars(self):
        html = (CDSC / "x_circularRTA.html").read_text(encoding="utf-8", errors="replace")
        self.assertIn("मर्जर", html)          # merger
        self.assertIn("एक्विजिशन", html)     # acquisition
        self.assertIn("बोनस", html)          # bonus

    def test_merger_pdf_preserved_with_provenance(self):
        pdf = CDSC / "rta_merger_2078-03-21.pdf"
        meta = json.loads((CDSC / "rta_merger_2078-03-21.fetch.json").read_text())
        raw = pdf.read_bytes()
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["sha256"])
        self.assertEqual(len(raw), meta["bytes"])
        self.assertEqual(meta["status"], 200)
        # image-scanned: no font/text operators -> OCR required for content
        self.assertFalse(b"/Font" in raw[:200000] or b"/Font" in raw)

    def test_ipolist_has_no_cohort_symbols(self):
        cohort = {r["symbol"] for r in csv.DictReader(
            (ROOT / "evidence/p150_symbol_evidence_match_report_2026-12-01.csv").open())}
        html = (CDSC / "x_ipolist.html").read_text(encoding="utf-8", errors="replace")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
        text = " ".join(re.sub(r"<[^>]+>", " ", r) for r in rows)
        # company-name tickers appear as "Name - TICKER (category)";
        # 'NABIL' also legitimately appears as issue manager 'NABIL
        # INVESTMENT BANKING LIMITED' for the NABILGF fund row.
        tickers = set(re.findall(r"-\s*([A-Z0-9]{2,12})\s*\(", text))
        self.assertTrue(tickers)  # sanity: ticker extraction worked
        self.assertFalse(tickers & cohort)


class FindingsArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(FINDINGS.read_text())

    def test_depth_verdict_and_notice_auth_recorded(self):
        self.assertIn("SHALLOW", self.doc["cdsc"]["depth_verdict"])
        self.assertEqual(self.doc["admitted_records"], 0)
        na = self.doc["nepse_notice_auth"]
        self.assertIn("BLOCKED", na["status"])
        self.assertIn("does NOT legitimately apply", na["finding"])

    def test_no_per_company_claims(self):
        # the verdict must not claim CDSC resolves cohort lifecycle needs
        self.assertIn("NONE_DIRECTLY", self.doc["cdsc"]["resolves_for_77_cohort"])


class MatrixUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(MATRIX.open()))

    def test_cdsc_paths_downgraded_and_flags_present(self):
        for r in self.rows:
            self.assertEqual(r["cdsc_depth_2026_12_01"], "SHALLOW_OPERATIONAL_ONLY")
            self.assertIn("BLOCKED_AUTH", r["notice_endpoint_2026_12_01"])
            self.assertNotIn("POSSIBLE_CDSC", r["resolution_paths"])

    def test_resolvable_count_dropped_to_partial_only(self):
        resolvable = [r for r in self.rows if r["any_resolvable"] == "True"]
        self.assertEqual(len(resolvable), 50)
        for r in resolvable:
            self.assertIn("PARTIAL_CURRENT_ISIN_ID", r["resolution_paths"])


if __name__ == "__main__":
    unittest.main()
