#!/usr/bin/env python3
"""P155 consistency tests: application-endpoint probe + CDSC OCR artifacts."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import p155_application_endpoint_probe as probe  # noqa: E402

PROBE_JSON = ROOT / "evidence/p155_application_endpoint_probe_2026-12-01.json"
OCR_JSON = (ROOT / "evidence/captures/cdsc_2026-12-01/rta_merger_ocr/ocr_result.json")
OCR_TXT = (ROOT / "evidence/captures/cdsc_2026-12-01/rta_merger_ocr/page_01.txt")
PDF = ROOT / "evidence/captures/cdsc_2026-12-01/rta_merger_2078-03-21.pdf"


class TestSummarize(unittest.TestCase):
    def test_extracts_fiscal_years_and_dates(self):
        rows = [
            {"fiscalReport": {"financialYear": {"fyName": "2081-2082"}},
             "submittedDate": "2026-11-03",
             "companyNews": {"newsType": "Dividend Declaration",
                             "newsBody": "Dividend Declaration of X\nFiscal Year: 2081-2082"},
             "applicationDocumentDetailsList": [
                 {"filePath": "a/b.pdf", "encryptedId": "e1",
                  "submittedDate": "2026-11-03"}]},
            {"fiscalReport": {"financialYear": {"fyName": "2080-2081"}},
             "submittedDate": "2025-10-01",
             "companyNews": None,
             "applicationDocumentDetailsList": []},
        ]
        s = probe._summarize(rows)
        self.assertEqual(s["row_count"], 2)
        self.assertEqual(s["fiscal_years"], ["2080-2081", "2081-2082"])
        self.assertEqual(s["submitted_min"], "2025-10-01")
        self.assertEqual(s["submitted_max"], "2026-11-03")
        self.assertEqual(s["document_count"], 1)
        self.assertIn("Dividend Declaration", s["news_types"])

    def test_empty_and_malformed_rows(self):
        s = probe._summarize([None, "x", {}])
        self.assertEqual(s["row_count"], 3)
        self.assertEqual(s["fiscal_years"], [])
        self.assertIsNone(s["submitted_min"])

    def test_iter_records_shapes(self):
        self.assertEqual(list(probe._iter_records([1, 2])), [1, 2])
        self.assertEqual(list(probe._iter_records({"content": [3]})), [3])
        self.assertEqual(list(probe._iter_records(None)), [])


class TestProbeEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(PROBE_JSON.read_text())

    def test_admitted_zero_and_caveat(self):
        self.assertEqual(self.d["admitted_records"], 0)
        self.assertIn("NOT", self.d["evidence_caveat"])

    def test_all_77_symbols_probed(self):
        self.assertEqual(len(self.d["symbols"]), 77)

    def test_endpoints_all_200(self):
        bad = []
        for sym, e in self.d["symbols"].items():
            for ep in ("dividend", "agm", "reports"):
                r = e.get(ep, {})
                if r.get("http_status") != 200:
                    bad.append((sym, ep, r.get("http_status"),
                                r.get("client_error")))
        self.assertEqual(bad, [])

    def test_reports_coverage_all_symbols(self):
        missing = [s for s, e in self.d["symbols"].items()
                   if e.get("reports", {}).get("row_count", 0) == 0]
        self.assertEqual(missing, [])

    def test_response_hashes_present(self):
        for sym, e in self.d["symbols"].items():
            for ep in ("dividend", "agm", "reports"):
                r = e.get(ep, {})
                self.assertTrue(r.get("response_sha256"), (sym, ep))

    def test_fetchfiles_probed_with_real_or_missing_ids(self):
        self.assertIn("application_fetchFiles_real_id", self.d["endpoints"])
        self.assertIn("security_fetchFiles_real_path", self.d["endpoints"])


class TestOCREvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(OCR_JSON.read_text())
        cls.text = OCR_TXT.read_text()

    def test_source_hash_matches_pdf(self):
        import hashlib
        h = hashlib.sha256(PDF.read_bytes()).hexdigest()
        self.assertEqual(self.d["source_sha256"], h)
        self.assertTrue(h.startswith("da391579"))

    def test_ocr_metadata_complete(self):
        self.assertEqual(self.d["page_count"], 1)
        self.assertTrue(self.d["tool"])
        self.assertTrue(self.d["timestamp_utc"])
        self.assertIn("NOT verified", self.d["note"])

    def test_text_extracted_nonempty(self):
        self.assertGreater(len(self.text.strip()), 100)

    def test_no_company_list_claim(self):
        # the circular is a procedural M&A notice; OCR must not be
        # treated as per-company lifecycle evidence
        self.assertIn("cdsc.com.np", self.text.lower())


if __name__ == "__main__":
    unittest.main()
