#!/usr/bin/env python3
"""P158 deterministic tests: acquisition tool on synthetic fixtures."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import p158_official_document_acquisition as acq  # noqa: E402


def _mini_pdf() -> bytes:
    """Smallest structurally valid PDF for fixtures (correct xref)."""
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 10 10]>>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs)+1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<</Size {len(objs)+1}/Root 1 0 R>>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode()
    return bytes(out)


class TestReferenceExtraction(unittest.TestCase):
    def _payload(self):
        return [{
            "id": 101, "applicationType": 39, "applicationStatus": 3,
            "companyNews": {"newsType": "Dividend Declaration",
                            "newsHeadline": "Dividend [TEST]",
                            "security": {"id": 55, "symbol": "TEST",
                                         "isin": "NPE000A00001"}},
            "fiscalReport": {"financialYear": {"fyName": "2080-2081"},
                             "reportTypeMaster": {"reportName": "Quarterly"}},
            "applicationDocumentDetailsList": [
                {"filePath": "co/2024-01-01/a.pdf",
                 "encryptedId": "enc123",
                 "documentType": 54, "submittedDate": "2024-01-02"},
                {"filePath": None, "encryptedId": None},
            ],
        }]

    def test_extracts_refs_with_context(self):
        refs = acq.build_references(
            {"dividend": self._payload(), "agm": [], "reports": []},
            "TEST", 7)
        self.assertEqual(len(refs), 1)  # doc without ids skipped
        r = refs[0]
        self.assertEqual(r["symbol"], "TEST")
        self.assertEqual(r["endpoint"], "dividend")
        self.assertEqual(r["id_kind"], "encryptedId")
        self.assertIn("encryptedId=enc123", r["fetch_path"])
        self.assertEqual(r["submitted_date"], "2024-01-02")
        self.assertEqual(r["isin_observed"], "NPE000A00001")
        self.assertTrue(r["reference_id"])

    def test_file_path_fallback(self):
        payload = [{"id": 1, "applicationDocumentDetailsList": [
            {"filePath": "x/y.pdf", "encryptedId": None}]}]
        refs = acq.build_references({"reports": payload}, "S", 1)
        self.assertEqual(refs[0]["id_kind"], "filePath")
        self.assertIn("fileLocation=x/y.pdf", refs[0]["fetch_path"])

    def test_reference_ids_deterministic(self):
        a = acq.build_references({"agm": self._payload()}, "T", 1)
        b = acq.build_references({"agm": self._payload()}, "T", 1)
        self.assertEqual(a[0]["reference_id"], b[0]["reference_id"])


class TestPdfValidation(unittest.TestCase):
    def test_valid_pdf_passes(self):
        self.assertEqual(acq._pdf_check(_mini_pdf()), [])

    def test_html_quarantined(self):
        probs = acq._pdf_check(b"<html><body>error</body></html>")
        self.assertIn("missing_pdf_magic", probs)
        self.assertIn("missing_eof_marker", probs)

    def test_truncated_pdf_flagged(self):
        probs = acq._pdf_check(b"%PDF-1.4\n1 0 obj")
        self.assertIn("missing_eof_marker", probs)

    def test_garbage_flagged(self):
        probs = acq._pdf_check(b"\x00\x01\x02not a pdf")
        self.assertTrue(probs)


class TestDownloader(unittest.TestCase):
    def test_retry_on_5xx_then_success(self):
        calls = []

        class FakeResp:
            def __init__(self, status, body=b""):
                self.status_code = status
                self.content = body
                self.headers = {}
                self.url = "https://x/"

        class FakeHTTP:
            def get(self, url, headers=None, timeout=None,
                    follow_redirects=False):
                calls.append(url)
                if len(calls) < 3:
                    return FakeResp(503)
                return FakeResp(200, _mini_pdf())

        class FakeClient:
            client = FakeHTTP()

            def getAuthorizationHeaders(self):
                return {}

        dl = acq._Downloader(FakeClient(), delay=0, timeout=5,
                             max_retries=3, max_bytes=1_000_000)
        r = dl.get_bytes("https://x/doc")
        self.assertEqual(r["http_status"], 200)
        self.assertEqual(len(calls), 3)
        self.assertEqual(r["attempts"], 3)

    def test_4xx_not_retried(self):
        calls = []

        class FakeResp:
            status_code = 404
            content = b"nope"
            headers = {}
            url = "https://x/"

        class FakeHTTP:
            def get(self, *a, **k):
                calls.append(1)
                return FakeResp()

        class FakeClient:
            client = FakeHTTP()

            def getAuthorizationHeaders(self):
                return {}

        dl = acq._Downloader(FakeClient(), delay=0, timeout=5,
                             max_retries=3, max_bytes=1_000_000)
        r = dl.get_bytes("https://x/doc")
        self.assertEqual(r["http_status"], 404)
        self.assertEqual(len(calls), 1)

    def test_size_cap(self):
        class FakeResp:
            status_code = 200
            content = b"%PDF-" + b"x" * 100
            headers = {}
            url = "https://x/"

        class FakeHTTP:
            def get(self, *a, **k):
                return FakeResp()

        class FakeClient:
            client = FakeHTTP()

            def getAuthorizationHeaders(self):
                return {}

        dl = acq._Downloader(FakeClient(), delay=0, timeout=5,
                             max_retries=1, max_bytes=50)
        r = dl.get_bytes("https://x/doc")
        self.assertEqual(r["error"], "response_too_large")
        self.assertEqual(r["body"], b"")


class TestFragmentRecord(unittest.TestCase):
    def _result(self, body=None, status=200, ctype="application/pdf"):
        return {"http_status": status, "body": body if body is not None else _mini_pdf(),
                "headers": {"Content-Type": ctype}, "final_url": "https://x/",
                "error": None, "attempts": 1}

    def test_clean_pdf_no_problems(self):
        rec = acq._fragment_record("cid", "https://x", self._result(),
                                   "payloads/content-a.bin", "SYM", 1,
                                   "ISIN", "2024-01-01", "reports", "other", {})
        self.assertEqual(rec["validation_problems"], [])
        self.assertEqual(rec["sha256"], acq._sha256(_mini_pdf()))
        self.assertEqual(rec["source_authority"], "official")

    def test_html_body_quarantined_via_problems(self):
        rec = acq._fragment_record("cid", "https://x",
                                   self._result(body=b"<html>err</html>",
                                                ctype="text/html"),
                                   None, "SYM", 1, "I", None, "agm",
                                   "corporate_action", {})
        self.assertTrue(rec["validation_problems"])

    def test_non200_flagged(self):
        rec = acq._fragment_record("cid", "https://x",
                                   self._result(status=500, body=b""),
                                   None, "S", 1, "I", None, "agm",
                                   "corporate_action", {})
        self.assertIn("http_status=500", rec["validation_problems"])
        self.assertIn("empty_body", rec["validation_problems"])


class TestContentDedup(unittest.TestCase):
    def test_two_refs_identical_bytes_share_one_payload(self):
        """Two distinct references (different URLs -> different
        capture_ids) returning identical PDF bytes must produce ONE
        shared payload object and TWO independent provenance records."""
        body = _mini_pdf()
        sha = acq._sha256(body)
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            content_seen: dict = {}

            # reference A
            cid_a = "p158-" + acq._sha256(b"https://x/docA")[:16]
            cid_b = "p158-" + acq._sha256(b"https://x/docB")[:16]
            self.assertNotEqual(cid_a, cid_b)

            rel_a, is_new_a = acq._store_payload(sha, body, out_dir,
                                                 content_seen)
            rel_b, is_new_b = acq._store_payload(sha, body, out_dir,
                                                 content_seen)
            self.assertTrue(is_new_a)
            self.assertFalse(is_new_b)
            self.assertEqual(rel_a, rel_b)

            # exactly one payload object on disk
            payloads = list((out_dir / "payloads").glob("*.bin"))
            self.assertEqual(len(payloads), 1)
            self.assertEqual(payloads[0].name,
                             f"content-{sha[:24]}.bin")

            # two independent provenance records, same payload, distinct ids
            def _result():
                return {"http_status": 200, "body": body,
                        "headers": {"Content-Type": "application/pdf"},
                        "final_url": "https://x/", "error": None,
                        "attempts": 1}
            rec_a = acq._fragment_record(cid_a, "https://x/docA",
                                         _result(), rel_a, "SYM_A", 1,
                                         "ISIN_A", "2024-01-01", "agm",
                                         "corporate_action",
                                         {"reference_id": "refA"})
            rec_b = acq._fragment_record(cid_b, "https://x/docB",
                                         _result(), rel_b, "SYM_B", 2,
                                         "ISIN_B", "2024-01-02", "reports",
                                         "other", {"reference_id": "refB"})
            self.assertEqual(rec_a["capture_id"], cid_a)
            self.assertEqual(rec_b["capture_id"], cid_b)
            self.assertEqual(rec_a["raw_path"], rec_b["raw_path"])
            self.assertEqual(rec_a["sha256"], rec_b["sha256"])
            self.assertEqual(rec_a["symbol"], "SYM_A")
            self.assertEqual(rec_b["symbol"], "SYM_B")
            self.assertEqual(rec_a["p158"]["reference_id"], "refA")
            self.assertEqual(rec_b["p158"]["reference_id"], "refB")
            self.assertEqual(rec_a["validation_problems"], [])
            self.assertEqual(rec_b["validation_problems"], [])

    def test_payload_hash_mismatch_raises(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            content_seen: dict = {}
            sha = acq._sha256(_mini_pdf())
            acq._store_payload(sha, _mini_pdf(), out_dir, content_seen)
            # corrupt the stored object, then attempt same-sha store
            target = out_dir / f"payloads/content-{sha[:24]}.bin"
            target.write_bytes(b"corrupted")
            content_seen.clear()
            with self.assertRaises(RuntimeError):
                acq._store_payload(sha, _mini_pdf(), out_dir, content_seen)


class TestInventoryArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inv_path = ROOT / "evidence/p158_document_reference_inventory.json"
        if not cls.inv_path.exists():
            raise unittest.SkipTest("inventory not yet generated")
        cls.d = json.loads(cls.inv_path.read_text())

    def test_admitted_zero(self):
        self.assertEqual(self.d["admitted_records"], 0)

    def test_all_refs_have_fetch_url_or_flagged(self):
        for r in self.d["references"]:
            self.assertTrue(r.get("fetch_url") or r.get("id_kind") is None)

    def test_reference_ids_unique(self):
        ids = [r["reference_id"] for r in self.d["references"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_caveat_present(self):
        self.assertIn("not admission", self.d["evidence_caveat"])


class TestLedgerArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = ROOT / "evidence/p158_acquisition_ledger.json"
        if not p.exists():
            raise unittest.SkipTest("ledger not yet generated")
        cls.d = json.loads(p.read_text())

    def test_every_reference_has_known_outcome(self):
        allowed = {"downloaded", "duplicate_content", "unavailable",
                   "invalid", "quarantined", "skipped_existing", "error"}
        for r in self.d["references"]:
            self.assertIn(r["outcome"], allowed, r)

    def test_downloaded_have_hash_and_path(self):
        for r in self.d["references"]:
            if r["outcome"] in ("downloaded", "duplicate_content",
                                "skipped_existing"):
                self.assertTrue(r.get("content_sha256"), r)
                self.assertTrue(r.get("raw_path") or
                                r["outcome"] == "skipped_existing", r)


if __name__ == "__main__":
    unittest.main()
