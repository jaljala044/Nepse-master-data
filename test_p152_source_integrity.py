#!/usr/bin/env python3
"""P152 adversarial regression tests — source-reference and provenance
integrity hardening of the P147/P148 capture intake.

Every case must fail closed. Fixtures are built in temp dirs; nothing
touches committed evidence or lifecycle records. Guarantees under test:

- empty/malformed/untrusted source references rejected
- declared authority kept separate from authenticated provenance
- trusted source origins and document identities validated
- real Gregorian effective dates + point-in-time consistency
- boolean/zero/malformed/out-of-range security IDs rejected
- strict manifest schema (top-level additionalProperties)
- streaming SHA-256 + byte-count verification on large files
"""
import hashlib
import importlib.util
import io
import json
import os
import contextlib
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "p147", ROOT / "tools" / "p147_capture_intake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_raw(d: Path, name: str, data: bytes) -> dict:
    (d / name).write_bytes(data)
    return {"sha256": hashlib.sha256(data).hexdigest(), "byte_size": len(data)}


def _manifest_for(d: Path, cap: dict, **top_over) -> dict:
    m = {
        "manifest_version": "p147.v1",
        "generated_at": "2026-12-01T00:00:00+00:00",
        "generated_by": "p152-adversarial-test",
        "captures": [cap],
    }
    m.update(top_over)
    return m


def _good_cap(d: Path, **over):
    info = _write_raw(d, "artifact.json", b'{"k":1}\n')
    cap = {
        "capture_id": "p150-001",
        "source_authority": "official",
        "source_url_or_document_id": "https://www.nepalstock.com.np/api/example",
        "retrieved_at": "2026-12-01T00:00:00+00:00",
        "capture_environment": "test",
        "content_type": "application/json",
        "raw_path": "artifact.json",
        "parser_version": "none",
        **info,
    }
    cap.update(over)
    return cap


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _errs(self, cap_over=None, top_over=None, raw_files=None):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            if raw_files:
                for name, data in raw_files.items():
                    (d / name).parent.mkdir(parents=True, exist_ok=True)
                    (d / name).write_bytes(data)
            cap = _good_cap(d, **(cap_over or {}))
            return self.mod.validate_manifest(
                _manifest_for(d, cap, **(top_over or {})), d,
                captures_root=d / "caps", check_prior_ids=False)


class TestSourceReferences(_Base):
    def test_empty_source_reference_rejected(self):
        for bad in ("", "   ", None, 123):
            errs = self._errs({"source_url_or_document_id": bad})
            self.assertTrue(any("source_url_or_document_id" in e for e in errs), bad)

    def test_malformed_source_reference_rejected(self):
        for bad in ("notaurl", "ftp://x", "javascript:alert(1)", "http://"):
            errs = self._errs({"source_url_or_document_id": bad})
            self.assertTrue(errs, bad)

    def test_official_claim_untrusted_host_rejected(self):
        for bad in ("https://evil-example.com/fake.pdf",
                    "https://nepalstock.com.evil.com/x",
                    "https://nepalstock.com.np.evil.org/x"):
            errs = self._errs({"source_url_or_document_id": bad})
            self.assertTrue(any("untrusted" in e for e in errs), bad)

    def test_official_claim_untrusted_doc_issuer_rejected(self):
        errs = self._errs({"source_url_or_document_id": "RANDOM/2026/001"})
        self.assertTrue(any("untrusted" in e for e in errs))

    def test_official_claim_trusted_origins_accepted(self):
        for good in ("https://nepalstock.com.np/api/x",
                     "https://newweb.nepalstock.com/doc",
                     "https://cdsc.com.np/record/1",
                     "NEPSE/classification/2026-01",
                     "SEBON/circular/2026-05"):
            errs = self._errs({"source_url_or_document_id": good})
            self.assertFalse(any("untrusted" in e or "malformed" in e
                                 for e in errs), (good, errs))

    def test_secondary_may_use_nonofficial_origin(self):
        errs = self._errs({
            "source_authority": "secondary",
            "source_url_or_document_id": "https://kaggle.com/dataset/x",
        })
        self.assertFalse(any("untrusted" in e for e in errs), errs)


class TestAuthorityVsProvenance(_Base):
    def test_authenticated_requires_official_authority(self):
        for basis in ("authenticated_endpoint", "authenticated_document"):
            errs = self._errs({
                "source_authority": "secondary",
                "authority_basis": basis,
            })
            self.assertTrue(any("authenticated" in e for e in errs), basis)

    def test_authenticated_with_untrusted_origin_rejected(self):
        errs = self._errs({
            "authority_basis": "authenticated_endpoint",
            "source_url_or_document_id": "https://evil-example.com/x",
        })
        self.assertTrue(any("untrusted" in e for e in errs))

    def test_authenticated_trusted_origin_accepted(self):
        errs = self._errs({
            "authority_basis": "authenticated_endpoint",
            "source_url_or_document_id": "https://nepalstock.com.np/api/x",
        })
        self.assertFalse(errs, errs)

    def test_unknown_authority_basis_rejected(self):
        errs = self._errs({"authority_basis": "fully_verified_trusted"})
        self.assertTrue(any("authority_basis" in e for e in errs))

    def test_provenance_status_separates_declared_from_authenticated(self):
        mod = self.mod
        declared = _good_cap(Path("/tmp"), authority_basis="declared_label")
        self.assertEqual(
            mod._provenance_status(declared, "url"), "DECLARED_OFFICIAL_UNVERIFIED")
        auth = _good_cap(Path("/tmp"), authority_basis="authenticated_endpoint")
        self.assertEqual(
            mod._provenance_status(auth, "url"), "AUTHENTICATED_ENDPOINT")
        # authenticated basis but untrusted origin must NOT upgrade
        evil = _good_cap(Path("/tmp"),
                         authority_basis="authenticated_endpoint",
                         source_url_or_document_id="https://evil.com/x")
        self.assertEqual(
            mod._provenance_status(evil, "url"), "DECLARED_OFFICIAL_UNVERIFIED")
        synth = _good_cap(Path("/tmp"), source_authority="synthetic")
        self.assertEqual(mod._provenance_status(synth, "doc_id"), "SYNTHETIC")


class TestDatesAndIdentity(_Base):
    def test_impossible_gregorian_effective_date_rejected(self):
        for bad in ("2026-02-30", "2025-13-01", "2025-00-10", "not-a-date"):
            errs = self._errs({"effective_date": bad})
            self.assertTrue(any("effective_date" in e for e in errs), bad)

    def test_effective_date_after_retrieval_rejected(self):
        errs = self._errs({"effective_date": "2026-12-02"})
        self.assertTrue(any("point-in-time" in e for e in errs))

    def test_effective_date_on_or_before_retrieval_accepted(self):
        errs = self._errs({"effective_date": "2026-11-30"})
        self.assertFalse(any("effective_date" in e for e in errs), errs)

    def test_security_id_bool_zero_malformed_range_rejected(self):
        for bad in (True, False, 0, -5, 1.5, "0", "00", "0007", "abc",
                    "12345678901", 10_000_000_000, {}, []):
            errs = self._errs({"security_id": bad})
            self.assertTrue(any("security_id" in e for e in errs), bad)

    def test_security_id_valid_values_accepted(self):
        for good in (1, 9306, 9999999999, "1", "9306", "7"):
            errs = self._errs({"security_id": good})
            self.assertFalse(any("security_id" in e for e in errs), (good, errs))


class TestStrictSchemaAndHashing(_Base):
    def test_unknown_top_level_field_rejected(self):
        errs = self._errs(top_over={"evil_field": "x"})
        self.assertTrue(any("unknown top-level" in e for e in errs))

    def test_generated_by_must_be_string(self):
        errs = self._errs(top_over={"generated_by": 42})
        self.assertTrue(any("generated_by" in e for e in errs))

    def test_generated_at_future_rejected(self):
        errs = self._errs(top_over={"generated_at": "2999-01-01T00:00:00+00:00"})
        self.assertTrue(any("generated_at" in e for e in errs))

    def test_parsed_path_traversal_rejected(self):
        errs = self._errs({"parsed_path": "../escape.json"})
        self.assertTrue(any("parsed_path" in e for e in errs))

    def test_streaming_hash_large_file(self):
        # 64 MiB artifact: streaming hash must match and validate cleanly.
        size = 64 << 20
        payload = (b"0123456789abcdef" * (size // 16))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "big.bin").write_bytes(payload)
            cap = _good_cap(d, raw_path="big.bin",
                            content_type="application/octet-stream",
                            **_write_raw(d, "ignored", b""))
            # rebuild cap fields for big.bin
            cap["sha256"] = hashlib.sha256(payload).hexdigest()
            cap["byte_size"] = len(payload)
            errs = self.mod.validate_manifest(
                _manifest_for(d, cap), d,
                captures_root=d / "caps", check_prior_ids=False)
            self.assertFalse(errs, errs[:5])

    def test_streaming_hash_detects_single_byte_tamper(self):
        payload = b"A" * (5 << 20)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "big.bin").write_bytes(payload)
            info = _write_raw(d, "big.bin", payload)
            cap = _good_cap(d, raw_path="big.bin",
                            content_type="application/octet-stream", **info)
            cap["sha256"] = hashlib.sha256(b"B" + payload[1:]).hexdigest()
            errs = self.mod.validate_manifest(
                _manifest_for(d, cap), d,
                captures_root=d / "caps", check_prior_ids=False)
            self.assertTrue(any("sha256" in e for e in errs))


class TestImportPreservesFullRecord(unittest.TestCase):
    """Import index must preserve the complete manifest record plus a
    separate provenance_status — declared authority never conflated with
    authenticated provenance."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load_module()

    def _apply(self, manifest_path: Path, caps_root: Path) -> int:
        self.mod.CAPTURES_ROOT = caps_root
        class A:
            manifest = str(manifest_path)
            apply = True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            return self.mod.cmd_import(A())

    def test_index_record_preserves_manifest_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            cap = _good_cap(d,
                            authority_basis="authenticated_endpoint",
                            security_id=9306,
                            effective_date="2026-11-30",
                            document_kind="security_classification",
                            retrieved_at="2026-12-01T00:00:00+00:00")
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, cap)))
            self.assertEqual(self._apply(mpath, caps), 0)
            idx = next(caps.rglob("import_index*.json"))
            rec = json.loads(idx.read_text())["captures"][0]
            # full manifest record preserved verbatim (index embeds **cap)
            for k, v in cap.items():
                self.assertEqual(rec[k], v, k)
            self.assertEqual(rec["source_authority"], "official")
            self.assertEqual(rec["authority_basis"], "authenticated_endpoint")
            self.assertEqual(rec["provenance_status"], "AUTHENTICATED_ENDPOINT")
            self.assertEqual(rec["admitted_records"], 0)
            # P149-compatible keys still present
            for k in ("capture_id", "stored_path", "sha256", "byte_size"):
                self.assertIn(k, rec)

    def test_declared_official_indexed_as_unverified_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            caps = d / "caps"
            cap = _good_cap(d)  # declared_label default
            mpath = d / "m.json"
            mpath.write_text(json.dumps(_manifest_for(d, cap)))
            self.assertEqual(self._apply(mpath, caps), 0)
            idx = next(caps.rglob("import_index*.json"))
            rec = json.loads(idx.read_text())["captures"][0]
            self.assertEqual(rec["source_authority"], "official")
            self.assertEqual(rec["provenance_status"],
                             "DECLARED_OFFICIAL_UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
