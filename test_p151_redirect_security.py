#!/usr/bin/env python3
"""P151 regression tests: official-source redirect security.

Mocks urllib opener; verifies URL validation, per-hop allowlist enforcement,
downgrade rejection, suffix-spoof rejection, credential/port/malformed URL
rejection, relative redirect resolution, provenance preservation, and
assemble() integrity (hash/size/path confinement/duplicate IDs).
"""
import hashlib
import importlib.util
import io
import json
import contextlib
import tempfile
import unittest
import urllib.error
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
OFF = MOD.OFFICIAL_HOSTS


class FakeResp:
    def __init__(self, status, headers=None, body=b"{}"):
        self.status = status
        self.headers = headers or {}
        self._body = body

    def read(self):
        return self._body

    def close(self):
        pass


def _http_error(code, headers=None, body=b""):
    return urllib.error.HTTPError("u", code, "m", headers or {}, None)


def _opener_seq(seq):
    """Build a fake opener returning/raising seq items in order."""
    calls = []

    class FakeOpener:
        def open(self, req, timeout=None):
            calls.append(req.full_url)
            item = seq[len(calls) - 1]
            if isinstance(item, Exception):
                raise item
            return item

    return FakeOpener(), calls


def _patch_opener(seq):
    opener, calls = _opener_seq(seq)
    return mock.patch.object(MOD.urllib.request, "build_opener",
                             return_value=opener), calls


class TestURLValidation(unittest.TestCase):
    def test_malformed_and_bad_urls(self):
        for url in ("not a url", "ftp://x.com/f", "https://user:pw@nepalstock.com.np/x",
                    "https://nepalstock.com.np:99999/x", "https://nepalstock.com.np:abc/x",
                    "https:///nohost", ""):
            errs = MOD._validate_fetch_url(url)
            self.assertTrue(errs, url)

    def test_valid_https_ok(self):
        self.assertEqual(MOD._validate_fetch_url(
            "https://nepalstock.com.np/api/x?page=1"), [])


class TestRedirectSecurity(unittest.TestCase):
    def test_official_to_unapproved_redirect_rejected(self):
        seq = [_http_error(301, {"Location": "https://evil.example.com/x"})]
        patch, calls = _patch_opener(seq)
        with patch:
            with self.assertRaises(MOD.FetchError) as cm:
                MOD.fetch_url("https://nepalstock.com.np/a",
                              5, allowed_hosts=OFF)
        self.assertIn("unapproved", str(cm.exception))

    def test_https_downgrade_rejected(self):
        seq = [_http_error(302, {"Location": "http://nepalstock.com.np/x"})]
        patch, _ = _patch_opener(seq)
        with patch:
            with self.assertRaises(MOD.FetchError):
                MOD.fetch_url("https://nepalstock.com.np/a", 5,
                              allowed_hosts=OFF)

    def test_official_to_official_redirect_allowed(self):
        seq = [
            _http_error(301, {"Location": "https://newweb.nepalstock.com/api/x"}),
            FakeResp(200, body=b"{}"),
        ]
        patch, calls = _patch_opener(seq)
        with patch:
            r = MOD.fetch_url("https://nepalstock.com.np/a", 5,
                              allowed_hosts=OFF)
        self.assertEqual(r["http_status"], 200)
        self.assertEqual(r["final_url"], "https://newweb.nepalstock.com/api/x")
        self.assertEqual(r["redirects"],
                         ["https://newweb.nepalstock.com/api/x"])
        self.assertEqual(len(r["hops"]), 2)

    def test_relative_redirect_resolved(self):
        seq = [
            _http_error(302, {"Location": "/api/v2/x"}),
            FakeResp(200, body=b"{}"),
        ]
        patch, calls = _patch_opener(seq)
        with patch:
            r = MOD.fetch_url("https://nepalstock.com.np/api/v1/x", 5,
                              allowed_hosts=OFF)
        self.assertEqual(r["final_url"], "https://nepalstock.com.np/api/v2/x")

    def test_suffix_spoof_rejected(self):
        for bad in ("https://evilnepalstock.com.np/x",
                    "https://nepalstock.com.np.evil.com/x",
                    "https://notnepalstock.com.np/x"):
            patch, _ = _patch_opener([FakeResp(200)])
            with patch:
                with self.assertRaises(MOD.FetchError):
                    MOD.fetch_url(bad, 5, allowed_hosts=OFF)

    def test_redirect_with_credentials_rejected(self):
        seq = [_http_error(302, {"Location": "https://user:pw@nepalstock.com.np/x"})]
        patch, _ = _patch_opener(seq)
        with patch:
            with self.assertRaises(MOD.FetchError):
                MOD.fetch_url("https://nepalstock.com.np/a", 5,
                              allowed_hosts=OFF)

    def test_too_many_redirects_rejected(self):
        seq = [_http_error(302, {"Location": f"https://nepalstock.com.np/r{i}"})
               for i in range(10)]
        patch, _ = _patch_opener(seq)
        with patch:
            with self.assertRaises(MOD.FetchError) as cm:
                MOD.fetch_url("https://nepalstock.com.np/a", 5,
                              allowed_hosts=OFF)
        self.assertIn("redirect", str(cm.exception).lower())

    def test_secondary_fetch_allows_nonofficial_https(self):
        seq = [
            _http_error(301, {"Location": "https://blog.example.com/x"}),
            FakeResp(200, body=b"{}"),
        ]
        patch, calls = _patch_opener(seq)
        with patch:
            r = MOD.fetch_url("https://mirror.example.com/a", 5,
                              allowed_hosts=None)
        self.assertEqual(r["http_status"], 200)
        self.assertEqual(r["final_url"], "https://blog.example.com/x")

    def test_cmd_fetch_official_redirect_off_allowlist_no_fragment(self):
        """End-to-end: official fetch redirected off-allowlist produces no
        intake-eligible fragment."""
        seq = [_http_error(301, {"Location": "https://evil.example.com/x"})]
        patch, _ = _patch_opener(seq)
        with tempfile.TemporaryDirectory() as td:
            class A:
                url = "https://nepalstock.com.np/api/x"
                symbol = "ADBL"
                document_kind = "security_classification"
                out_dir = td
                capture_id = "redir-test"
                security_id = None
                isin = None
                effective_date = None
                source_authority = "official"
                environment = "test"
                timeout = 5.0
            with patch:
                rc = MOD.cmd_fetch(A())
            self.assertEqual(rc, 1)
            self.assertEqual(list(Path(td).rglob("*.fetch.json")), [])
            self.assertEqual(list(Path(td).rglob("*.bin")), [])


class TestAssembleIntegrity(unittest.TestCase):
    def _frag(self, root: Path, cid="cap-1", raw_name="a.bin",
              data=b"{}", **over):
        fdir = root / "fragments"
        fdir.mkdir(parents=True, exist_ok=True)
        (fdir / raw_name).write_bytes(data)
        rec = {
            "capture_id": cid,
            "source_authority": "official",
            "source_url_or_document_id": "https://nepalstock.com.np/x",
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "test",
            "content_type": "application/json",
            "sha256": hashlib.sha256(data).hexdigest(),
            "byte_size": len(data),
            "raw_path": f"fragments/{raw_name}",
            "document_kind": "security_classification",
            "symbol": "ADBL",
            "request_url": "https://nepalstock.com.np/api/x",
            "final_url": "https://nepalstock.com.np/api/x",
            "redirects": [],
            "hops": [{"url": "https://nepalstock.com.np/api/x", "status": 200}],
            "http_status": 200,
            "validation_problems": [],
        }
        rec.update(over)
        (fdir / f"{cid}-{raw_name}.fetch.json").write_text(json.dumps(rec))
        return rec

    def _assemble(self, root):
        class A:
            fragments = [str(root)]
            manifest_out = str(root / "m.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = MOD.cmd_assemble(A())
        return rc, buf.getvalue()

    def test_valid_fragment_assembles(self):
        with tempfile.TemporaryDirectory() as td:
            self._frag(Path(td))
            rc, _ = self._assemble(Path(td))
            self.assertEqual(rc, 0)
            m = json.loads((Path(td) / "m.json").read_text())
            self.assertEqual(len(m["captures"]), 1)

    def test_raw_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            self._frag(r, raw_name="a.bin", data=b"{}")
            # tamper raw after fragment written
            (r / "fragments" / "a.bin").write_bytes(b'{"evil":1}')
            rc, out = self._assemble(r)
            self.assertEqual(rc, 1)
            self.assertIn("mismatch", out)

    def test_raw_size_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            self._frag(r)
            rec_file = next((r / "fragments").glob("*.fetch.json"))
            rec = json.loads(rec_file.read_text())
            rec["byte_size"] = 9999
            rec_file.write_text(json.dumps(rec))
            rc, _ = self._assemble(r)
            self.assertEqual(rc, 1)

    def test_traversal_raw_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            outside = Path(td).parent / "outside_p151.bin"
            outside.write_bytes(b"{}")
            try:
                self._frag(r, raw_path="../outside_p151.bin")
                rc, out = self._assemble(r)
                self.assertEqual(rc, 1)
            finally:
                outside.unlink(missing_ok=True)

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            outside = Path(td).parent / "secret_p151.bin"
            outside.write_bytes(b"{}")
            try:
                (r / "fragments").mkdir()
                link = r / "fragments" / "link.bin"
                link.symlink_to(outside)
                self._frag.__wrapped__ if False else None
                # write fragment pointing at symlink
                data = b"{}"
                rec = {
                    "capture_id": "cap-sym", "source_authority": "official",
                    "source_url_or_document_id": "https://nepalstock.com.np/x",
                    "retrieved_at": "2026-12-01T00:00:00+00:00",
                    "capture_environment": "t", "content_type": "application/json",
                    "sha256": hashlib.sha256(data).hexdigest(), "byte_size": 2,
                    "raw_path": "fragments/link.bin",
                    "document_kind": "other", "symbol": "X",
                    "validation_problems": [],
                }
                (r / "fragments" / "cap-sym.fetch.json").write_text(json.dumps(rec))
                rc, out = self._assemble(r)
                self.assertEqual(rc, 1)
            finally:
                outside.unlink(missing_ok=True)

    def test_duplicate_capture_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            self._frag(r, cid="dup-1", raw_name="a.bin")
            self._frag(r, cid="dup-1", raw_name="b.bin", data=b"{}")
            rc, out = self._assemble(r)
            self.assertEqual(rc, 1)
            self.assertIn("duplicate", out)

    def test_problem_fragment_still_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            self._frag(r, validation_problems=["http_status=500"])
            rc, _ = self._assemble(r)
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
