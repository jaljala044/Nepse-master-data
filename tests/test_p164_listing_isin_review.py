#!/usr/bin/env python3
"""P164 tests — listing/ISIN document review. Synthetic fixtures only."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p164 = _load("p164_review", ROOT / "tools" / "p164_listing_isin_review.py")

PAYLOAD = b"%PDF-1.4 fake-bytes-for-hash-only"
SHA = hashlib.sha256(PAYLOAD).hexdigest()

LISTING_TEXT = ("The shares of the company were listed on Nepal Stock "
                "Exchange with effect from 2079/11/25.")
BOILERPLATE = ("a) The shares of the microfinance are listed on Nepal "
               "Stock Exchange. The share price is determined by the "
               "market.")
ISIN_TEXT = ("Securities Identification Number ISIN: NPL000000001 "
             "shall be used for trading.")
NOISE_TEXT = ("Unaudited Financial Results (Quarterly). Cash and cash "
              "equivalents 630,317. Loans and advances to customers.")


def _entry(rid, category, sha=SHA, symbol="TEST", **kw):
    e = {"reference_id": rid, "capture_id": f"cap-{rid}",
         "classification": category, "symbol": symbol,
         "sha256": sha, "byte_size": len(PAYLOAD),
         "raw_path": f"payloads/{rid}.bin",
         "endpoint": "reports",
         "document_metadata": {"report_type": "Quarterly Report",
                               "submitted_date": "2024-01-01"}}
    e.update(kw)
    return e


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.acq = self.tmp / "acq"
        (self.acq / "payloads").mkdir(parents=True)

    def _write(self, rid, data=PAYLOAD):
        p = self.acq / "payloads" / f"{rid}.bin"
        p.write_bytes(data)
        return p

    def _review(self, entry, texts):
        self._write(entry["reference_id"])
        with mock.patch.object(p164, "_pdf_page_texts",
                               return_value=(texts, False, None)):
            return p164.review_entry(entry, self.acq)


class TestReview(Fixture):
    def test_direct_listing_with_date(self):
        r = self._review(_entry("r1", "listing_commencement"),
                         [LISTING_TEXT])
        self.assertEqual(r["classification"], "DIRECT_PRIMARY_EVIDENCE")
        self.assertEqual(r["effective_date"], "2079/11/25")
        self.assertTrue(r["payload_hash_verified"])
        self.assertEqual(r["pages"], 1)
        self.assertTrue(r["evidence"])
        self.assertIn("event_date_candidate", r["supports_fact"])
        self.assertEqual(r["review_status"], "reviewed")

    def test_partial_listing_boilerplate(self):
        r = self._review(_entry("r1", "listing_commencement"),
                         [BOILERPLATE])
        self.assertEqual(r["classification"], "PARTIAL_PRIMARY_EVIDENCE")
        self.assertIsNone(r["effective_date"])
        self.assertIn("listed_status_statement", r["supports_fact"])

    def test_no_relevant_evidence(self):
        r = self._review(_entry("r1", "isin_identity"), [NOISE_TEXT])
        self.assertEqual(r["classification"], "NO_RELEVANT_EVIDENCE")
        self.assertEqual(r["confidence"], "high")
        self.assertEqual(r["isin_values_found"], [])
        self.assertTrue(r["unresolved_questions"])

    def test_isin_value_direct(self):
        r = self._review(_entry("r1", "isin_identity"), [ISIN_TEXT])
        self.assertEqual(r["classification"], "DIRECT_PRIMARY_EVIDENCE")
        self.assertIn("NPL000000001", r["isin_values_found"])
        self.assertIn("isin_value_present", r["supports_fact"])

    def test_missing_payload_unreadable(self):
        r = p164.review_entry(_entry("ghost", "listing_commencement"),
                              self.acq)
        self.assertEqual(r["classification"], "UNREADABLE_OR_INCOMPLETE")
        self.assertIn("payload_missing", r["notes"])

    def test_hash_mismatch_unreadable(self):
        self._write("r1", b"tampered-bytes")
        r = p164.review_entry(_entry("r1", "listing_commencement"),
                              self.acq)
        self.assertEqual(r["classification"], "UNREADABLE_OR_INCOMPLETE")
        self.assertIn("payload_hash_mismatch", r["notes"])
        self.assertFalse(r["payload_hash_verified"])

    def test_garbled_text_unreadable(self):
        # printable but encoding-corrupted extraction (no common
        # words) must not yield NO_RELEVANT_EVIDENCE
        garbage = " ".join(f"xqz{ i}vkw" for i in range(60))
        r = self._review(_entry("r1", "isin_identity"), [garbage])
        self.assertEqual(r["classification"], "UNREADABLE_OR_INCOMPLETE")
        self.assertIn("garbled_text_encoding", r["notes"])

    def test_pdf_parse_failure_unreadable(self):
        self._write("r1")
        with mock.patch.object(
                p164, "_pdf_page_texts",
                return_value=(None, False, "pdf_parse_error:X")):
            r = p164.review_entry(_entry("r1", "isin_identity"), self.acq)
        self.assertEqual(r["classification"], "UNREADABLE_OR_INCOMPLETE")

    def test_ambiguous_multiple_isins(self):
        txt = ISIN_TEXT + " Another ISIN: US1234567890 applies."
        r = self._review(_entry("r1", "isin_identity"), [txt])
        self.assertEqual(r["classification"], "AMBIGUOUS")
        self.assertEqual(len(r["isin_values_found"]), 2)

    def test_symbol_basis_document_text(self):
        txt = NOISE_TEXT + " TEST corporation results."
        r = self._review(_entry("r1", "isin_identity", symbol="TEST"),
                         [txt])
        self.assertEqual(r["symbol_basis"], "document_text")

    def test_run_review_deterministic_and_conflicts(self):
        entries = [
            _entry("r1", "listing_commencement"),
            _entry("r2", "isin_identity", symbol="OTHER"),
            _entry("r3", "isin_identity", symbol="TEST"),
        ]
        queue = {"entries": entries,
                 "ledger_generated_at": "2026-12-01T00:00:00Z"}
        qp = self.tmp / "queue.json"
        qp.write_text(json.dumps(queue))
        for rid in ("r1", "r2", "r3"):
            self._write(rid)
        texts_map = {"r1": [LISTING_TEXT], "r2": [NOISE_TEXT],
                     "r3": [ISIN_TEXT]}
        real = p164._pdf_page_texts

        def fake(path):
            rid = Path(path).stem
            return texts_map.get(rid, [NOISE_TEXT]), False, None

        with mock.patch.object(p164, "_pdf_page_texts", side_effect=fake):
            r1 = p164.run_review(qp, self.acq, stamp="t")
            r2 = p164.run_review(qp, self.acq, stamp="t")
        self.assertEqual(
            json.dumps(r1["documents"], sort_keys=True),
            json.dumps(r2["documents"], sort_keys=True))
        self.assertEqual(r1["targets_expected"], 3)
        self.assertEqual(r1["admitted_records"], 0)
        # OTHER has only a NO_RELEVANT isin doc -> unresolved fact
        self.assertTrue(any(u["symbol"] == "OTHER"
                            for u in r1["unresolved_facts"]))
        self.assertFalse(any(u["symbol"] == "TEST"
                             for u in r1["unresolved_facts"]))

    def test_quarantined_and_unavailable_not_targeted(self):
        entries = [_entry("q1", "other"),
                   _entry("u1", "unclassified")]
        queue = {"entries": entries}
        qp = self.tmp / "queue.json"
        qp.write_text(json.dumps(queue))
        r = p164.run_review(qp, self.acq, stamp="t")
        self.assertEqual(r["targets_expected"], 0)
        self.assertEqual(r["documents"], [])


if __name__ == "__main__":
    unittest.main()
