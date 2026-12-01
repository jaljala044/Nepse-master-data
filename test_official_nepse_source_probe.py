"""Consistency checks for Agent-4 official-source access artifacts.

Network-free: validates committed evidence files only.
"""
import csv
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIAG = ROOT / "evidence/official_source_access_diagnostics_2026-12-01.json"
CAPTURE = ROOT / "evidence/captures/official_nepse_2026-12-01"
MATRIX = ROOT / "evidence/official_source_coverage_matrix_77_2026-12-01.csv"
COHORT = ROOT / "evidence/p150_symbol_evidence_match_report_2026-12-01.csv"


class DiagnosticsArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(DIAG.read_text())
        cls.by_name = {r["name"]: r for r in cls.doc["results"]}

    def test_all_inventory_endpoints_present(self):
        expected = {"security_classification", "security_list", "company_list",
                    "security_detail", "security_price_volume_history",
                    "news_notice_all", "holiday_list", "today_price",
                    "cdsc_home", "cdsc_circulars", "cdsc_pressrelease",
                    "cdsc_bond_debenture", "cdsc_ipolist", "iporesult_cdsc",
                    "nepse_legacy_site", "nepalstock_www_api_notice",
                    "newweb_nepalstock"}
        self.assertEqual(set(self.by_name), expected)

    def test_nepse_api_endpoints_reachable_via_anonymous_token(self):
        for name in ("security_classification", "security_list", "company_list",
                     "security_detail", "security_price_volume_history",
                     "news_notice_all", "holiday_list", "today_price"):
            with self.subTest(endpoint=name):
                r = self.by_name[name]
                self.assertEqual(r["http_status"], 200)
                self.assertEqual(r["method"], "nepse_client_anonymous_token")
                self.assertIsNone(r["failure_class"])
                self.assertTrue(r["response_sha256"])

    def test_cdsc_apex_endpoints_reachable(self):
        for name in ("cdsc_home", "cdsc_circulars", "cdsc_pressrelease",
                     "cdsc_bond_debenture", "cdsc_ipolist", "iporesult_cdsc"):
            with self.subTest(endpoint=name):
                self.assertEqual(self.by_name[name]["http_status"], 200)

    def test_dead_and_rejected_endpoints_classified_not_conflated(self):
        self.assertEqual(self.by_name["nepse_legacy_site"]["failure_class"],
                         "curl_error_curl: (6) Could not resolve host: nepse.com.np")
        self.assertEqual(self.by_name["newweb_nepalstock"]["failure_class"],
                         "curl_error_curl: (6) Could not resolve host: newweb.nepalstock.com")
        self.assertEqual(self.by_name["nepalstock_www_api_notice"]["http_status"], 401)
        self.assertEqual(self.by_name["nepalstock_www_api_notice"]["failure_class"],
                         "http_4xx_5xx")

    def test_p150_correction_documented(self):
        self.assertIn("fingerprint", self.doc["p150_correction"])
        self.assertEqual(self.doc["admitted_records"], 0)


class ClassificationCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bins = sorted(CAPTURE.glob("classification-page-*.bin"))
        cls.rows = []
        for b in cls.bins:
            cls.rows += json.loads(b.read_text())["content"]

    def test_three_pages_281_rows(self):
        self.assertEqual(len(self.bins), 3)
        self.assertEqual(len(self.rows), 281)

    def test_raw_bytes_match_recorded_hashes(self):
        for meta_path in sorted(CAPTURE.glob("*.fetch.json")):
            meta = json.loads(meta_path.read_text())
            raw = (CAPTURE / meta["raw_file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["raw_sha256"])
            self.assertEqual(len(raw), meta["raw_bytes"])
            self.assertEqual(meta["source_authority"], "official")
            self.assertEqual(meta["retrieval_method"], "nepse_client_anonymous_token")
            self.assertFalse(meta["credentials_used"] if "credentials_used" in meta else False)

    def test_summary_present_and_review_only(self):
        summary = json.loads((CAPTURE / "capture-summary.json").read_text())
        self.assertEqual(summary["admitted_records"], 0)
        self.assertEqual(summary["credentials_used"], False)
        self.assertEqual(len(summary["pages_meta"]), 3)


class CoverageMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with MATRIX.open() as f:
            cls.rows = list(csv.DictReader(f))
        with COHORT.open() as f:
            cls.cohort = {r["symbol"] for r in csv.DictReader(f)}
        cls.cls = {}
        for b in sorted(CAPTURE.glob("classification-page-*.bin")):
            for r in json.loads(b.read_text())["content"]:
                cls.cls[r["symbol"]] = r

    def test_matrix_covers_exactly_the_77_cohort(self):
        self.assertEqual(len(self.rows), 77)
        self.assertEqual({r["symbol"] for r in self.rows}, self.cohort)

    def test_every_symbol_has_official_classification_fields(self):
        for r in self.rows:
            with self.subTest(symbol=r["symbol"]):
                self.assertTrue(r["security_id"])
                self.assertTrue(r["isin"])
                self.assertTrue(r["listingDate"])
                self.assertTrue(r["tradingStartDate"])
                self.assertEqual(r["permittedToTrade"], "Y")
                # cross-check against raw capture
                raw = self.cls[r["symbol"]]
                self.assertEqual(str(raw["id"]), r["security_id"])
                self.assertEqual(raw["isin"], r["isin"])

    def test_resolution_paths_use_only_documented_classes(self):
        allowed = ("POSSIBLE_", "PARTIAL_", "NOT_AVAILABLE_", "COVERAGE_GAP_")
        for r in self.rows:
            for path in r["resolution_paths"].split(" | "):
                self.assertTrue(path.startswith(allowed), path)

    def test_no_admissions(self):
        self.assertTrue(all(r["admitted_records"] == "0" for r in self.rows))


if __name__ == "__main__":
    unittest.main()
