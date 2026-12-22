#!/usr/bin/env python3
"""P152 regression tests — official-evidence provenance bypass closure.

A manually constructed or modified P150 fragment / P147 manifest capture
must not enter the intake pipeline as official evidence unless its
provenance passes independent URL validation on BOTH layers:

  - tools/p150_public_source_capture.py assemble() re-validates every
    provenance URL (request_url, final_url, hops, redirects) against the
    official-host allowlist before emitting a p147.v1 manifest.
  - tools/p147_capture_intake.py validate_manifest() independently
    requires source_authority=official captures to carry an approved
    official https URL (exact host match, no userinfo, valid port).

All network access is mocked; no real fetches.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


intake = _load("p147_intake", ROOT / "tools" / "p147_capture_intake.py")
p150 = _load("p150_capture", ROOT / "tools" / "p150_public_source_capture.py")

OFFICIAL_URL = "https://nepalstock.com.np/api/security/floorsheet"
EVIL_URL = "https://evil.example.com/x"
SPOOF_URL = "https://nepalstock.com.np.evil.com/x"


def _write_raw(base: Path, name: str = "raw.bin", blob: bytes = b"{}") -> str:
    (base / name).write_bytes(blob)
    return name


def _cap(cid: str, url: str, authority: str = "official",
         extra: dict | None = None) -> dict:
    cap = {
        "capture_id": cid,
        "source_authority": authority,
        "source_url_or_document_id": url,
        "retrieved_at": "2026-12-01T00:00:00+00:00",
        "capture_environment": "test",
        "content_type": "application/json",
        "sha256": hashlib.sha256(b"{}").hexdigest(),
        "byte_size": 2,
        "raw_path": "raw.bin",
        "parser_version": "none",
    }
    if extra:
        cap.update(extra)
    return cap


def _manifest(caps: list[dict]) -> dict:
    return {
        "manifest_version": "p147.v1",
        "generated_at": "2026-12-01T00:00:00+00:00",
        "generated_by": "test",
        "captures": caps,
    }


class IntakeOfficialProvenance(unittest.TestCase):
    """Direct intake bypass attempts via validate_manifest."""

    def _errors(self, cap: dict):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            _write_raw(d)
            return intake.validate_manifest(
                _manifest([cap]), d, captures_root=d / "cap",
                check_prior_ids=False)

    def _official_errs(self, cap: dict):
        return [e for e in self._errors(cap) if "official" in e]

    def test_valid_official_url_accepted(self):
        self.assertEqual(self._official_errs(_cap("ok-1", OFFICIAL_URL)), [])

    def test_third_party_url_rejected(self):
        errs = self._official_errs(_cap("evil-1", EVIL_URL))
        self.assertTrue(any("official" in e for e in errs))

    def test_suffix_spoof_rejected(self):
        errs = self._official_errs(_cap("spoof-1", SPOOF_URL))
        self.assertTrue(errs)

    def test_http_downgrade_rejected(self):
        errs = self._official_errs(
            _cap("http-1", "http://nepalstock.com.np/api/x"))
        self.assertTrue(errs)

    def test_userinfo_rejected(self):
        errs = self._official_errs(
            _cap("ui-1", "https://user:pw@nepalstock.com.np/api/x"))
        self.assertTrue(errs)

    def test_invalid_port_rejected(self):
        errs = self._official_errs(
            _cap("port-1", "https://nepalstock.com.np:99999/api/x"))
        self.assertTrue(errs)

    def test_document_id_cannot_be_official(self):
        errs = self._official_errs(_cap("doc-1", "NEPSE-NOTICE-2026-001"))
        self.assertTrue(errs)

    def test_secondary_with_official_host_allowed_but_not_official_kind(self):
        # secondary authority may cite any URL but cannot claim official
        # document kinds — already enforced; here just confirm no official
        # URL error fires for secondary.
        errs = self._errors(_cap("sec-1", EVIL_URL, authority="secondary",
                                 extra={"document_kind": "other"}))
        self.assertFalse(any("official authority" in e for e in errs))

    def test_synthetic_cannot_claim_official_document_kind(self):
        errs = self._errors(_cap(
            "syn-1", OFFICIAL_URL, authority="synthetic",
            extra={"document_kind": "floorsheet"}))
        self.assertTrue(any("cannot claim official document_kind" in e
                            for e in errs))

    def test_metadata_edit_cannot_promote_secondary_to_official(self):
        # Flipping authority to official without valid URL fails.
        errs = self._official_errs(_cap("flip-1", EVIL_URL,
                                        authority="official"))
        self.assertTrue(errs)


class AssembleOfficialProvenance(unittest.TestCase):
    """Forged/modified P150 fragments must fail assemble()."""

    def _frag(self, td: Path, rec: dict, blob: bytes = b"{}") -> Path:
        fdir = td / "fragments"
        fdir.mkdir(exist_ok=True)
        raw = fdir / "raw.bin"
        raw.write_bytes(blob)
        rec = dict(rec)
        rec["raw_path"] = "fragments/raw.bin"
        rec["sha256"] = hashlib.sha256(blob).hexdigest()
        rec["byte_size"] = len(blob)
        fp = fdir / f"{rec['capture_id']}.fetch.json"
        fp.write_text(json.dumps(rec))
        return fp

    def _base_rec(self, **kw) -> dict:
        rec = {
            "capture_id": "cap-1",
            "source_authority": "official",
            "request_url": OFFICIAL_URL,
            "final_url": OFFICIAL_URL,
            "http_status": 200,
            "content_type": "application/json",
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "test",
            "symbol": "NABIL",
        }
        rec.update(kw)
        return rec

    def _run_assemble(self, td: Path):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = p150.cmd_assemble(argparse_ns(td, td / "manifest.json"))
        return rc, buf.getvalue()

    def test_forged_official_fragment_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec(
                request_url=EVIL_URL, final_url=EVIL_URL))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)
            self.assertIn("official provenance URL rejected", out)

    def test_modified_final_url_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec(
                final_url="https://nepalstock.com.np.evil.com/x"))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)

    def test_missing_provenance_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            rec = self._base_rec()
            del rec["final_url"]
            self._frag(td, rec)
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)
            self.assertIn("lacks", out)

    def test_redirect_hop_to_unapproved_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec(
                hops=[{"url": OFFICIAL_URL, "status": 302},
                      {"url": EVIL_URL, "status": 200}]))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)

    def test_redirects_list_to_unapproved_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec(
                redirects=[OFFICIAL_URL, SPOOF_URL]))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)

    def test_valid_official_fragment_accepted(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec())
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 0, out)
            manifest = json.loads((td / "manifest.json").read_text())
            cap = manifest["captures"][0]
            self.assertEqual(cap["source_authority"], "official")
            self.assertEqual(cap["source_url_or_document_id"], OFFICIAL_URL)

    def test_secondary_fragment_unaffected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            self._frag(td, self._base_rec(
                source_authority="secondary",
                request_url=EVIL_URL, final_url=EVIL_URL,
                capture_id="cap-2"))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 0, out)

    def test_raw_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            fdir = td / "fragments"
            fdir.mkdir()
            (fdir / "raw.bin").write_bytes(b"tampered")
            rec = self._base_rec()
            rec["raw_path"] = "fragments/raw.bin"
            rec["capture_environment"] = "test"
            rec["sha256"] = hashlib.sha256(b"{}").hexdigest()
            rec["byte_size"] = 2
            (fdir / "cap-1.fetch.json").write_text(json.dumps(rec))
            rc, out = self._run_assemble(td)
            self.assertEqual(rc, 1)


import argparse  # noqa: E402  (kept at bottom to mirror tool CLI shape)


def argparse_ns(root: Path, manifest_out: Path):
    return argparse.Namespace(fragments=[str(root)],
                              manifest_out=str(manifest_out))


if __name__ == "__main__":
    unittest.main()
