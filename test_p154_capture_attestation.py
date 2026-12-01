#!/usr/bin/env python3
"""P154 regression tests — fetch-time evidence authenticity.

A modified fragment must not acquire trusted capture authenticity by
recomputing its own hash or editing metadata: the HMAC-SHA256 attestation
is keyed by an operator-held secret outside the repo, binds every
capture field plus the whole-fragment SHA-256, and is re-verified at
assemble time. All operations use temp dirs; no repo writes, no network.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p154 = _load("p154_att", ROOT / "tools" / "p154_capture_attestation.py")
p150 = _load("p150_cap", ROOT / "tools" / "p150_public_source_capture.py")
intake = _load("p147_int", ROOT / "tools" / "p147_capture_intake.py")

KEY = b"p154-test-key-material-0123456789abcdef"
KEY_HEX = hashlib.sha256(KEY).hexdigest()
OFFICIAL_URL = "https://nepalstock.com.np/api/x"


class Fixture(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.td,
                                                            ignore_errors=True))
        self.keyfile = self.td / "capture.key"
        self.keyfile.write_bytes(KEY)
        self.fragdir = self.td / "run" / "fragments"
        self.fragdir.mkdir(parents=True)
        (self.fragdir / "raw.bin").write_bytes(b"{}")
        self.rec = {
            "capture_id": "cap-1",
            "source_authority": "official",
            "request_url": OFFICIAL_URL,
            "final_url": OFFICIAL_URL,
            "redirects": [OFFICIAL_URL],
            "hops": [{"url": OFFICIAL_URL, "status": 200}],
            "http_status": 200,
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "test",
            "content_type": "application/json",
            "sha256": hashlib.sha256(b"{}").hexdigest(),
            "byte_size": 2,
            "raw_path": "fragments/raw.bin",
            "document_kind": "floorsheet",
            "symbol": "NABIL",
        }
        self.frag = self.fragdir / "cap-1.fetch.json"
        self.frag.write_text(json.dumps(self.rec))
        self.attest = self.fragdir / "cap-1.attest.json"

    def _attest(self, frag=None, out=None):
        frag = frag or self.frag
        out = out or p154.attest_path(frag)
        args = argparse.Namespace(fragment=str(frag), key_file=str(self.keyfile),
                                  out=str(out) if out else None)
        return p154.cmd_attest(args)

    def _verify(self, frag=None, attest=None, keyfile="__default__"):
        frag = frag or self.frag
        attest = attest or p154.attest_path(frag)
        kf = self.keyfile if keyfile == "__default__" else keyfile
        args = argparse.Namespace(fragment=str(frag),
                                  attest=str(attest) if attest else None,
                                  key_file=str(kf) if kf else None)
        return p154.cmd_verify(args)

    def _assemble(self, keyfile="__default__"):
        buf = io.StringIO()
        ns = argparse.Namespace(
            fragments=[str(self.fragdir.parent)],
            manifest_out=str(self.td / "manifest.json"),
            attest_key_file=(str(self.keyfile) if keyfile == "__default__"
                             else keyfile))
        with redirect_stdout(buf):
            rc = p150.cmd_assemble(ns)
        return rc, buf.getvalue()


class AttestVerify(Fixture):
    def test_roundtrip_verified(self):
        self.assertEqual(self._attest(), 0)
        self.assertTrue(self.attest.is_file())
        self.assertEqual(self._verify(), 0)

    def test_env_key_accepted(self):
        os.environ["NEPSE_CAPTURE_KEY"] = KEY_HEX
        try:
            args = argparse.Namespace(fragment=str(self.frag),
                                      key_file=None, out=None)
            self.assertEqual(p154.cmd_attest(args), 0)
            self.assertEqual(self._verify(keyfile=None), 0)
        finally:
            del os.environ["NEPSE_CAPTURE_KEY"]

    def test_no_key_refused(self):
        os.environ.pop("NEPSE_CAPTURE_KEY", None)
        args = argparse.Namespace(fragment=str(self.frag), key_file=None,
                                  out=None)
        self.assertEqual(p154.cmd_attest(args), 1)

    def test_key_file_inside_repo_refused(self):
        inside = ROOT / "test_p154_tmp.key"
        inside.write_bytes(KEY)
        self.addCleanup(inside.unlink, missing_ok=True)
        args = argparse.Namespace(fragment=str(self.frag),
                                  key_file=str(inside), out=None)
        self.assertEqual(p154.cmd_attest(args), 1)

    def test_short_key_refused(self):
        short = self.td / "short.key"
        short.write_bytes(b"tiny")
        args = argparse.Namespace(fragment=str(self.frag),
                                  key_file=str(short), out=None)
        self.assertEqual(p154.cmd_attest(args), 1)

    def test_wrong_key_fails(self):
        self._attest()
        other = self.td / "other.key"
        other.write_bytes(b"x" * 32)
        self.assertEqual(self._verify(keyfile=other), 1)


class TamperResistance(Fixture):
    """Editing the fragment — even recomputing its own sha256 — must
    break verification because the attestation binds every field plus
    the whole-fragment digest."""

    def _edit_and_verify(self, mutate) -> int:
        self._attest()
        rec = json.loads(self.frag.read_text())
        mutate(rec)
        # attacker "fixes" self-consistent hashes after editing
        rec["sha256"] = hashlib.sha256(b"{}").hexdigest()
        rec["byte_size"] = 2
        self.frag.write_text(json.dumps(rec))
        return self._verify()

    def test_modified_url_detected(self):
        self.assertEqual(self._edit_and_verify(
            lambda r: r.update(final_url="https://evil.example.com/x")), 1)

    def test_modified_timestamp_detected(self):
        self.assertEqual(self._edit_and_verify(
            lambda r: r.update(retrieved_at="2026-01-01T00:00:00+00:00")), 1)

    def test_modified_redirect_chain_detected(self):
        self.assertEqual(self._edit_and_verify(
            lambda r: r.update(redirects=["https://evil.example.com/"])), 1)

    def test_modified_capture_id_detected(self):
        self.assertEqual(self._edit_and_verify(
            lambda r: r.update(capture_id="cap-evil")), 1)

    def test_modified_metadata_detected(self):
        self.assertEqual(self._edit_and_verify(
            lambda r: r.update(symbol="WRONG")), 1)

    def test_attest_file_payload_tamper_detected(self):
        self._attest()
        doc = json.loads(self.attest.read_text())
        doc["payload"]["final_url"] = "https://evil.example.com/x"
        self.attest.write_text(json.dumps(doc))
        self.assertEqual(self._verify(), 1)

    def test_attest_file_signature_tamper_detected(self):
        self._attest()
        doc = json.loads(self.attest.read_text())
        doc["signature"] = "hmac-sha256:" + "0" * 64
        self.attest.write_text(json.dumps(doc))
        self.assertEqual(self._verify(), 1)

    def test_recomputed_self_hash_does_not_help(self):
        # Even a fully self-consistent rewrite fails: fragment_sha256
        # and bound fields differ from the signed payload.
        self.assertEqual(self._edit_and_verify(lambda r: r.update(
            http_status=201, content_type="text/html")), 1)


class AssembleIntegration(Fixture):
    def test_valid_attestation_marks_verified(self):
        self._attest()
        rc, out = self._assemble()
        self.assertEqual(rc, 0, out)
        man = json.loads((self.td / "manifest.json").read_text())
        cap = man["captures"][0]
        self.assertEqual(cap["attestation_status"], "VERIFIED")
        self.assertRegex(cap["attestation_sha256"], r"^[0-9a-f]{64}$")

    def test_tampered_attestation_rejects_assemble(self):
        self._attest()
        doc = json.loads(self.attest.read_text())
        doc["payload"]["request_url"] = "https://evil.example.com/x"
        self.attest.write_text(json.dumps(doc))
        rc, out = self._assemble()
        self.assertEqual(rc, 1)
        self.assertIn("attestation INVALID", out)
        self.assertFalse((self.td / "manifest.json").exists())

    def test_attestation_without_key_rejects(self):
        self._attest()
        rc, out = self._assemble(keyfile=None)
        self.assertEqual(rc, 1)
        self.assertIn("key unavailable", out)

    def test_no_attestation_still_assembles_unverified(self):
        # Agent-4 compatibility: pre-P154 fragments assemble but are
        # explicitly flagged, never upgraded.
        rc, out = self._assemble()
        self.assertEqual(rc, 0, out)
        man = json.loads((self.td / "manifest.json").read_text())
        cap = man["captures"][0]
        self.assertEqual(cap["attestation_status"], "DECLARED_UNATTESTED")
        self.assertIsNone(cap["attestation_sha256"])

    def test_intake_accepts_attestation_fields(self):
        self._attest()
        rc, _ = self._assemble()
        self.assertEqual(rc, 0)
        man_path = self.td / "manifest.json"
        # point raw_path at real file relative to manifest dir
        man = json.loads(man_path.read_text())
        with tempfile.TemporaryDirectory() as md:
            mdir = Path(md)
            (mdir / "raw.bin").write_bytes(b"{}")
            man["captures"][0]["raw_path"] = "raw.bin"
            mpath = mdir / "m.json"
            mpath.write_text(json.dumps(man))
            errs = intake.validate_manifest(
                man, mdir, captures_root=mdir / "cap",
                check_prior_ids=False)
            self.assertFalse(any("attestation" in e for e in errs), errs)

    def test_intake_rejects_bad_attestation_status(self):
        cap = {
            "capture_id": "a1", "source_authority": "secondary",
            "source_url_or_document_id": "https://mirror.example.com/x",
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "t", "content_type": "application/json",
            "sha256": hashlib.sha256(b"{}").hexdigest(), "byte_size": 2,
            "raw_path": "raw.bin", "parser_version": "none",
            "attestation_status": "TRUSTED_FORGED",
        }
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "raw.bin").write_bytes(b"{}")
            man = {"manifest_version": "p147.v1",
                   "generated_at": "2026-12-01T00:00:00+00:00",
                   "generated_by": "t", "captures": [cap]}
            errs = intake.validate_manifest(
                man, d, captures_root=d / "cap", check_prior_ids=False)
            self.assertTrue(any("attestation_status" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
