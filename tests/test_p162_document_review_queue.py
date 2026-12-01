#!/usr/bin/env python3
"""P162 tests — reconciliation, payload access, review queue.

Synthetic fixtures only; deterministic output; no real NEPSE data.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p162 = _load("p162_queue", ROOT / "tools" / "p162_document_review_queue.py")

PDF_BYTES = (b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n"
             b"trailer<</Root 1 0 R>>\n%%EOF\n")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Fixture(unittest.TestCase):
    """Two inventory refs; ledger covers one downloaded + one
    unavailable; third inventory ref pending (not in ledger)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.acq = self.tmp / "acq"
        (self.acq / "fragments").mkdir(parents=True)
        (self.acq / "payloads").mkdir()

        self.payload = PDF_BYTES
        self.sha = _sha(self.payload)
        (self.acq / "payloads" / f"content-{self.sha[:24]}.bin").write_bytes(
            self.payload)

        def frag(rid, cid, sha, size, raw):
            return {"capture_id": cid, "sha256": sha, "byte_size": size,
                    "raw_path": raw, "p158": {"reference_id": rid},
                    "request_url": "https://x/", "http_status": 200}

        self.refs = [
            {"reference_id": "r1", "symbol": "AAA", "endpoint": "dividend",
             "news_type": "Dividend Declaration", "submitted_date": "2024-01-01",
             "isin_observed": "NPE1", "security_id_observed": 1},
            {"reference_id": "r2", "symbol": "BBB", "endpoint": "reports",
             "report_type": "Quarterly Report", "fiscal_year": "2023-2024",
             "submitted_date": "2024-02-01"},
            {"reference_id": "r3", "symbol": "CCC", "endpoint": "agm",
             "news_type": "AGM", "submitted_date": "2024-03-01"},
        ]
        self.inventory = {"references": self.refs}
        self.inv_path = self.tmp / "inv.json"
        self.inv_path.write_text(json.dumps(self.inventory))

        raw = f"payloads/content-{self.sha[:24]}.bin"
        (self.acq / "fragments" / "cap-r1.fetch.json").write_text(
            json.dumps(frag("r1", "cap-r1", self.sha, len(self.payload), raw)))
        self.ledger = {"generated_at": "2026-12-01T00:00:00+00:00",
                       "references": [
            {"reference_id": "r1", "capture_id": "cap-r1",
             "outcome": "downloaded", "content_sha256": self.sha,
             "byte_size": len(self.payload), "raw_path": raw,
             "endpoint": "dividend", "submitted_date": "2024-01-01"},
            {"reference_id": "r2", "capture_id": "cap-r2",
             "outcome": "unavailable", "endpoint": "reports",
             "submitted_date": "2024-02-01"},
            # r3 pending: absent from ledger
        ]}
        self.led_path = self.tmp / "led.json"
        self.led_path.write_text(json.dumps(self.ledger))

    def test_reconcile_counts_and_pending(self):
        r = p162.reconcile(self.inv_path, self.led_path, self.acq)
        self.assertEqual(r["references_in_inventory"], 3)
        self.assertEqual(r["references_in_ledger"], 2)
        self.assertEqual(r["outcome_counts"].get("downloaded"), 1)
        self.assertEqual(r["outcome_counts"].get("unavailable"), 1)
        self.assertEqual(r["references_pending_in_ledger"], 1)
        self.assertEqual(r["pending_reference_ids"], ["r3"])
        self.assertEqual(r["missing_fragments"], [])
        self.assertEqual(r["fragment_mismatches"], [])
        self.assertEqual(r["missing_payloads"], [])
        self.assertEqual(r["admitted_records"], 0)

    def test_reconcile_missing_payload_detected(self):
        (self.acq / "payloads" / f"content-{self.sha[:24]}.bin").unlink()
        r = p162.reconcile(self.inv_path, self.led_path, self.acq)
        self.assertEqual(len(r["missing_payloads"]), 1)
        self.assertEqual(r["missing_payloads"][0]["reference_id"], "r1")

    def test_reconcile_missing_fragment_detected(self):
        (self.acq / "fragments" / "cap-r1.fetch.json").unlink()
        r = p162.reconcile(self.inv_path, self.led_path, self.acq)
        self.assertEqual(len(r["missing_fragments"]), 1)

    def test_reconcile_fragment_field_mismatch(self):
        fp = self.acq / "fragments" / "cap-r1.fetch.json"
        d = json.loads(fp.read_text())
        d["sha256"] = "0" * 64
        fp.write_text(json.dumps(d))
        r = p162.reconcile(self.inv_path, self.led_path, self.acq)
        self.assertTrue(any("sha256_mismatch" in str(m)
                            for m in r["fragment_mismatches"]))

    def test_reconcile_ledger_ref_not_in_inventory(self):
        self.ledger["references"].append(
            {"reference_id": "ghost", "capture_id": "cap-g",
             "outcome": "unavailable"})
        self.led_path.write_text(json.dumps(self.ledger))
        r = p162.reconcile(self.inv_path, self.led_path, self.acq)
        self.assertIn("ghost", r["ledger_refs_not_in_inventory"])

    def test_access_manifest_hash_verified(self):
        a = p162.access_manifest(self.acq, self.led_path)
        self.assertEqual(a["payloads_total"], 1)
        self.assertEqual(a["payloads_present"], 1)
        self.assertEqual(a["payloads_hash_verified"], 1)
        self.assertFalse(a["blocked_raw_artifact_access"])
        self.assertEqual(a["payloads"][0]["referenced_by"], 1)

    def test_access_manifest_missing_and_mismatch(self):
        p = self.acq / "payloads" / f"content-{self.sha[:24]}.bin"
        p.unlink()
        a = p162.access_manifest(self.acq, self.led_path)
        self.assertTrue(a["blocked_raw_artifact_access"])
        self.assertEqual(a["payloads_missing"], [self.sha])
        # corrupt bytes -> hash mismatch
        p.write_bytes(b"corrupted")
        a = p162.access_manifest(self.acq, self.led_path)
        self.assertEqual(a["payloads_hash_mismatch"], [self.sha])
        self.assertFalse(a["payloads"][0]["hash_verified"])
        # P162 fix: mismatch alone must also block raw-artifact access
        self.assertTrue(a["blocked_raw_artifact_access"])

    def test_access_manifest_valid_payload_permits_access(self):
        a = p162.access_manifest(self.acq, self.led_path)
        self.assertTrue(a["payloads"][0]["exists"])
        self.assertTrue(a["payloads"][0]["hash_verified"])
        self.assertFalse(a["blocked_raw_artifact_access"])

    def test_queue_valid_payload_accessible_and_hash_verified(self):
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=False)
        e = q["entries"][0]
        self.assertTrue(e["payload_present"])
        self.assertTrue(e["payload_hash_verified"])
        self.assertTrue(e["accessible"])

    def test_queue_missing_payload_not_accessible(self):
        (self.acq / "payloads" / f"content-{self.sha[:24]}.bin").unlink()
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=True)
        e = q["entries"][0]
        self.assertFalse(e["payload_present"])
        self.assertFalse(e["payload_hash_verified"])
        self.assertFalse(e["accessible"])
        self.assertEqual(e["pdf_basis"], "not_run")

    def test_queue_hash_mismatch_blocks_access_and_pdf(self):
        # Corrupted payload: present on disk but wrong bytes -> the
        # recorded SHA-256 cannot be reproduced, so the document must
        # never be accessible or PDF-verified.
        (self.acq / "payloads" / f"content-{self.sha[:24]}.bin"
         ).write_bytes(b"corrupted-payload")
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=True)
        e = q["entries"][0]
        self.assertTrue(e["payload_present"])
        self.assertFalse(e["payload_hash_verified"])
        self.assertFalse(e["accessible"])
        self.assertEqual(e["pdf_basis"], "not_run")
        self.assertIsNone(e["pdf_category"])
        self.assertEqual(e["classification_basis"], "metadata_only")

    def test_access_manifest_byte_size_mismatch_blocks(self):
        # Ledger records a wrong byte_size -> fail closed even though
        # the payload bytes hash correctly is impossible here; the
        # recorded size itself is inconsistent with the artifact.
        self.ledger["references"][0]["byte_size"] = 999999
        self.led_path.write_text(json.dumps(self.ledger))
        a = p162.access_manifest(self.acq, self.led_path)
        self.assertEqual(a["payloads_size_mismatch"], [self.sha])
        self.assertTrue(a["blocked_raw_artifact_access"])
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=False)
        self.assertFalse(q["entries"][0]["accessible"])
        self.assertFalse(q["entries"][0]["payload_size_verified"])

    def test_all_command_verifies_hashes_by_default(self):
        # `all` must hash-verify by default: a corrupted payload yields
        # accessible=false and blocked_raw_artifact_access=true without
        # any opt-out flag.
        (self.acq / "payloads" / f"content-{self.sha[:24]}.bin"
         ).write_bytes(b"corrupted-payload")
        out = self.tmp / "out"
        out.mkdir()
        argv = ["p162", "all", "--inventory", str(self.inv_path),
                "--ledger", str(self.led_path),
                "--acquisition-dir", str(self.acq),
                "--out-dir", str(out), "--stamp", "t1"]
        old = sys.argv
        sys.argv = argv
        try:
            self.assertEqual(p162.main(), 0)
        finally:
            sys.argv = old
        q = json.loads((out / "p162_document_review_queue_t1.json")
                       .read_text())
        a = json.loads((out / "p162_payload_accessibility_t1.json")
                       .read_text())
        self.assertEqual(q["hash_verification"], "enabled")
        self.assertFalse(q["entries"][0]["accessible"])
        self.assertFalse(q["entries"][0]["payload_hash_verified"])
        self.assertTrue(a["blocked_raw_artifact_access"])
        self.assertEqual(a["payloads_hash_mismatch"], [self.sha])

    def test_queue_fields_and_determinism(self):
        q1 = p162.build_queue(self.inv_path, self.led_path, self.acq,
                              verify_hashes=False, pdf_classify=False)
        q2 = p162.build_queue(self.inv_path, self.led_path, self.acq,
                              verify_hashes=False, pdf_classify=False)
        def stable(q):
            q = dict(q)
            q.pop("generated_at", None)
            return json.dumps(q, sort_keys=True)
        self.assertEqual(stable(q1), stable(q2))
        self.assertEqual(q1["documents_queued"], 1)  # only r1 accessible
        e = q1["entries"][0]
        for k in ("reference_id", "capture_id", "symbol", "endpoint",
                  "document_metadata", "sha256", "payload_present",
                  "preliminary_category", "classification",
                  "classification_basis", "classification_confidence",
                  "review_priority", "priority_reason", "review_status"):
            self.assertIn(k, e)
        self.assertEqual(e["classification_basis"], "metadata_only")
        self.assertEqual(e["review_status"], "pending")
        self.assertEqual(e["sha256"], self.sha)
        self.assertEqual(q1["admitted_records"], 0)

    def test_queue_duplicate_payloads_both_queued(self):
        # second ledger ref sharing the same content sha (duplicate_content)
        raw = f"payloads/content-{self.sha[:24]}.bin"
        (self.acq / "fragments" / "cap-r1b.fetch.json").write_text(json.dumps(
            {"capture_id": "cap-r1b", "sha256": self.sha,
             "byte_size": len(self.payload), "raw_path": raw,
             "p158": {"reference_id": "r1b"}}))
        self.refs.append({"reference_id": "r1b", "symbol": "AAA",
                          "endpoint": "dividend"})
        self.inventory["references"] = self.refs
        self.inv_path.write_text(json.dumps(self.inventory))
        self.ledger["references"].append(
            {"reference_id": "r1b", "capture_id": "cap-r1b",
             "outcome": "duplicate_content", "content_sha256": self.sha,
             "byte_size": len(self.payload), "raw_path": raw,
             "endpoint": "dividend"})
        self.led_path.write_text(json.dumps(self.ledger))
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=False)
        self.assertEqual(q["documents_queued"], 2)
        ids = {e["reference_id"] for e in q["entries"]}
        self.assertEqual(ids, {"r1", "r1b"})

    def test_queue_malformed_metadata_safe(self):
        self.refs[0] = {"reference_id": "r1"}  # strip all metadata
        self.inventory["references"] = self.refs
        self.inv_path.write_text(json.dumps(self.inventory))
        q = p162.build_queue(self.inv_path, self.led_path, self.acq,
                             verify_hashes=False, pdf_classify=False)
        e = q["entries"][0]
        self.assertEqual(e["classification"], "other")
        self.assertEqual(e["classification_basis"], "metadata_only")

    def test_meta_classification_categories(self):
        self.assertEqual(p162._meta_category(
            {"endpoint": "dividend", "news_type": "Dividend Declaration"}),
            "agm_dividend")
        self.assertEqual(p162._meta_category(
            {"endpoint": "reports", "report_type": "Quarterly Report"}),
            "financial_report")
        self.assertEqual(p162._meta_category({}), "other")


if __name__ == "__main__":
    unittest.main()
