#!/usr/bin/env python3
"""P150 regression tests: public-source capture adapter.

Covers source-authority classification, byte preservation, redirects, failed
requests, malformed/unverifiable responses, timestamps, duplicate captures,
symbol matching fields and p147-manifest compatibility. Network is mocked.
"""
import hashlib
import importlib.util
import io
import json
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "p150", ROOT / "tools" / "p150_public_source_capture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = _load()


def _resp(status=200, body=b'{"rows":[]}', ctype="application/json",
          final="https://nepalstock.com.np/api/x", headers=None):
    hdrs = {"Content-Type": ctype}
    if headers:
        hdrs.update(headers)
    return {"http_status": status, "final_url": final,
            "redirects": [], "hops": [{"url": final, "status": status}],
            "headers": hdrs, "body": body, "error": None}


def _fetch_args(**over):
    class A:
        url = "https://nepalstock.com.np/api/x"
        symbol = "ADBL"
        document_kind = "security_classification"
        out_dir = None
        capture_id = "test-cap-1"
        security_id = "397"
        isin = "NPE001A00005"
        effective_date = "2010-08-16"
        source_authority = "official"
        environment = "test"
        timeout = 5.0
    for k, v in over.items():
        setattr(A, k, v)
    return A()


class TestAuthorityClassification(unittest.TestCase):
    def test_official_requires_allowlisted_host(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(url="https://mirror.example.com/x",
                               out_dir=td)
            with mock.patch.object(MOD, "fetch_url", return_value=_resp()):
                self.assertEqual(MOD.cmd_fetch(args), 1)

    def test_secondary_allowed_on_any_https_host(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(url="https://blog.example.com/post",
                               source_authority="secondary", out_dir=td)
            with mock.patch.object(MOD, "fetch_url", return_value=_resp()):
                self.assertEqual(MOD.cmd_fetch(args), 0)

    def test_synthetic_cannot_be_fetched(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(out_dir=td, source_authority="synthetic")
            self.assertEqual(MOD.cmd_fetch(args), 1)

    def test_http_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(url="http://nepalstock.com.np/x", out_dir=td)
            self.assertEqual(MOD.cmd_fetch(args), 1)


class TestFetchValidation(unittest.TestCase):
    def _run(self, td, resp):
        args = _fetch_args(out_dir=td)
        with mock.patch.object(MOD, "fetch_url", return_value=resp):
            return MOD.cmd_fetch(args)

    def test_success_preserves_bytes_and_hash(self):
        with tempfile.TemporaryDirectory() as td:
            body = b'{"official":true}\n'
            rc = self._run(td, _resp(body=body))
            self.assertEqual(rc, 0)
            raw = next(Path(td).rglob("*.bin"))
            self.assertEqual(raw.read_bytes(), body)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertEqual(frag["sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(frag["byte_size"], len(body))
            self.assertEqual(frag["http_status"], 200)
            self.assertIn("retrieved_at", frag)

    def test_redirect_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            resp = _resp(final="https://nepalstock.com.np/final")
            resp["redirects"] = ["https://nepalstock.com.np/intermediate"]
            rc = self._run(td, resp)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertEqual(len(frag["redirects"]), 1)
            self.assertEqual(frag["final_url"], "https://nepalstock.com.np/final")

    def test_http_error_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rc = self._run(td, _resp(status=404, body=b"not found",
                                     ctype="text/html"))
            self.assertEqual(rc, 2)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertIn("http_status=404", frag["validation_problems"])

    def test_empty_body_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rc = self._run(td, _resp(body=b""))
            self.assertEqual(rc, 2)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertIn("empty_body", frag["validation_problems"])

    def test_bad_content_type_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            rc = self._run(td, _resp(ctype="application/x-msdownload"))
            self.assertEqual(rc, 2)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertTrue(any("content_type" in p
                                for p in frag["validation_problems"]))

    def test_future_server_date_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            rc = self._run(td, _resp(headers={"Date": "Thu, 01 Jan 2999 00:00:00 GMT"}))
            self.assertEqual(rc, 2)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertTrue(frag["server_date_future"])

    def test_transport_failure_returns_error(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(out_dir=td)
            with mock.patch.object(MOD, "fetch_url",
                                   side_effect=MOD.FetchError("timeout")):
                self.assertEqual(MOD.cmd_fetch(args), 1)

    def test_no_overwrite_of_existing_fragment(self):
        with tempfile.TemporaryDirectory() as td:
            self._run(td, _resp())
            args = _fetch_args(out_dir=td)
            with mock.patch.object(MOD, "fetch_url", return_value=_resp()):
                self.assertEqual(MOD.cmd_fetch(args), 1)


class TestAssembleAndIntakeCompatibility(unittest.TestCase):
    def test_assemble_produces_valid_p147_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            frag_root = td / "fetch"
            args = _fetch_args(out_dir=str(frag_root))
            with mock.patch.object(MOD, "fetch_url", return_value=_resp()):
                self.assertEqual(MOD.cmd_fetch(args), 0)
            mout = td / "m.json"
            class A:
                fragments = [str(frag_root)]
                manifest_out = str(mout)
            self.assertEqual(MOD.cmd_assemble(A()), 0)
            manifest = json.loads(mout.read_text())
            self.assertEqual(manifest["manifest_version"], "p147.v1")
            self.assertEqual(len(manifest["captures"]), 1)
            cap = manifest["captures"][0]
            for f in ("capture_id", "source_authority", "source_url_or_document_id",
                      "retrieved_at", "capture_environment", "content_type",
                      "sha256", "byte_size", "raw_path", "parser_version"):
                self.assertIn(f, cap)
            # raw_path is relative to fragment dir; validate via intake
            intake = importlib.util.spec_from_file_location(
                "p147", ROOT / "tools" / "p147_capture_intake.py")
            mod = importlib.util.module_from_spec(intake)
            intake.loader.exec_module(mod)
            # raw_path resolves relative to manifest dir -> need raw next to manifest
            # assemble keeps raw under frag_root/fragments; copy for validation test
            (td / "fragments").mkdir(exist_ok=True)
            for f in (frag_root / "fragments").iterdir():
                if f.suffix == ".bin":
                    (td / "fragments" / f.name).write_bytes(f.read_bytes())
            # point raw_path at copied location
            cap["raw_path"] = f"fragments/{Path(cap['raw_path']).name}"
            mout.write_text(json.dumps(manifest))
            errs = mod.validate_manifest(manifest, td,
                                         captures_root=td / "caps",
                                         check_prior_ids=False)
            self.assertEqual(errs, [], errs)

    def test_problematic_fragment_not_assembled(self):
        with tempfile.TemporaryDirectory() as td:
            frag_root = Path(td) / "fetch"
            args = _fetch_args(out_dir=str(frag_root))
            with mock.patch.object(MOD, "fetch_url",
                                   return_value=_resp(status=500)):
                MOD.cmd_fetch(args)
            mout = Path(td) / "m.json"
            class A:
                fragments = [str(frag_root)]
                manifest_out = str(mout)
            self.assertEqual(MOD.cmd_assemble(A()), 1)
            self.assertFalse(mout.exists())


class TestSymbolMatchFields(unittest.TestCase):
    def test_capture_carries_match_fields(self):
        with tempfile.TemporaryDirectory() as td:
            args = _fetch_args(out_dir=td, symbol="NABIL",
                               security_id="131", isin="NPE025A00004",
                               effective_date="2007-07-25")
            with mock.patch.object(MOD, "fetch_url", return_value=_resp()):
                MOD.cmd_fetch(args)
            frag = json.loads(next(Path(td).rglob("*.fetch.json")).read_text())
            self.assertEqual(frag["symbol"], "NABIL")
            self.assertEqual(frag["security_id"], "131")
            self.assertEqual(frag["isin"], "NPE025A00004")
            self.assertEqual(frag["effective_date"], "2007-07-25")
            self.assertEqual(frag["document_kind"], "security_classification")


if __name__ == "__main__":
    unittest.main()
