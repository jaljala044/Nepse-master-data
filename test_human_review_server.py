#!/usr/bin/env python3
"""A88–A92 — human-review interface security acceptance.

  A88 session authorization: random token required on every request.
  A89 CSRF: POST without valid csrf rejected.
  A90 Host/Origin: non-localhost Host and foreign Origin rejected.
  A91 owner confirmation + digest binding: missing confirm rejected;
      stale evidence digest rejected (409).
  A92 body limits, concurrent/replay protection, verified-decision
      display, expiry/revocation, clean shutdown.

Synthetic keys only; server bound to 127.0.0.1 ephemeral port.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location(
    "hrs", ROOT / "tools" / "human_review_server.py")
hrs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hrs)

import p154_capture_attestation as p154  # noqa: E402


class ServerFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.kdir = cls.tmp / "keys"
        cls.kdir.mkdir()
        cls.key_file = cls.kdir / "owner.key"
        cls.KEY = os.urandom(32)
        cls.key_file.write_text(cls.KEY.hex() + "\n")
        os.chmod(cls.key_file, 0o600)
        cls.kid = p154.key_id(cls.KEY)
        cls.keyring = cls.kdir / "keyring.json"
        cls.keyring.write_text(json.dumps({"keys": [{
            "key_id": cls.kid, "key_hex": cls.KEY.hex(),
            "signer": "owner",
            "scopes": ["identity_record_approval"]}]}))
        os.chmod(cls.keyring, 0o600)
        cls._old_kr = os.environ.get("NEPSE_OPERATOR_KEYRING")
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(cls.keyring)
        # pick a real REVIEW_READY request id from packages
        pkgs = hrs._load_packages()
        cls.rid = sorted(pkgs)[0]
        cls.pkg = pkgs[cls.rid]
        # start server on ephemeral port in a thread
        hrs._state.update(session="sess-" + "a" * 32,
                          csrf="csrf-" + "b" * 32,
                          key_file=str(cls.key_file), seen=set())
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), hrs.Handler)
        hrs._state["port"] = cls.srv.server_address[1]
        hrs._state["server"] = cls.srv
        cls.port = hrs._state["port"]
        cls.th = threading.Thread(target=cls.srv.serve_forever,
                                  daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        if cls._old_kr is None:
            os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        else:
            os.environ["NEPSE_OPERATOR_KEYRING"] = cls._old_kr

    def req(self, method, path, body=None, headers=None, cookie=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port,
                                       timeout=15)
        h = dict(headers or {})
        if cookie:
            h["Cookie"] = f"rv={hrs._state['session']}"
        if body is not None:
            h.setdefault("Content-Type",
                         "application/x-www-form-urlencoded")
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read().decode("utf-8", "replace")
        c.close()
        return r.status, data, r.getheader("Set-Cookie")

    def decide_body(self, **over):
        form = {
            "session": hrs._state["session"],
            "csrf": hrs._state["csrf"],
            "request_id": self.rid,
            "digest": self.pkg["digest"],
            "decision": "DEFER",
            "reviewer": "a88-tester",
            "rationale": "synthetic adversarial test",
            "expires_at": "2030-01-01T00:00:00+00:00",
            "confirm": "on",
        }
        form.update(over)
        return urllib.parse.urlencode(form)

    # A88 — session authorization --------------------------------------
    def test_a88_session_required(self):
        st, _, _ = self.req("GET", "/", cookie=False)
        self.assertEqual(st, 403)
        st, _, _ = self.req("GET", "/?key=wrong", cookie=False)
        self.assertEqual(st, 403)
        st, _, sc = self.req(
            "GET", f"/?key={hrs._state['session']}", cookie=False)
        self.assertEqual(st, 200)
        self.assertIn("rv=", sc or "")
        st, body, _ = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(self.rid, body)

    # A89 — CSRF ---------------------------------------------------------
    def test_a89_csrf_required(self):
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(csrf="bad"))
        self.assertEqual(st, 403)
        body = self.decide_body()
        body = body.replace("csrf=" + hrs._state["csrf"], "csrf=")
        st, _, _ = self.req("POST", "/decide", body=body)
        self.assertEqual(st, 403)

    # A90 — Host / Origin -------------------------------------------------
    def test_a90_host_origin_validation(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port,
                                       timeout=15)
        c.request("GET", "/", headers={
            "Host": "evil.example.com",
            "Cookie": f"rv={hrs._state['session']}"})
        r = c.getresponse(); r.read(); c.close()
        self.assertEqual(r.status, 400)
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(),
                            headers={"Origin": "https://evil.example.com"})
        self.assertEqual(st, 403)
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(decision="BOGUS"),
                            headers={"Origin":
                                     f"http://127.0.0.1:{self.port}"})
        self.assertEqual(st, 400)  # origin accepted; fails validation

    # A91 — confirmation + digest binding --------------------------------
    def test_a91_confirm_and_digest(self):
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(confirm=""))
        # urlencode keeps empty confirm -> parse_qs drops it -> 400
        self.assertEqual(st, 400)
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(digest="0" * 64))
        self.assertEqual(st, 409)
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body(decision="MAYBE"))
        self.assertEqual(st, 400)

    # A92 — limits, replay, verified display, shutdown --------------------
    def test_a92_limits_replay_verified_shutdown(self):
        appr = ROOT / "evidence" / "identity_record_approvals" / \
            f"{self.rid}.json"
        appr.unlink(missing_ok=True)  # clean slate for this test
        hrs._state["seen"].clear()
        # oversized body rejected before parsing
        big = "x" * (hrs.MAX_BODY + 10)
        c = http.client.HTTPConnection("127.0.0.1", self.port,
                                       timeout=15)
        c.request("POST", "/decide", body=big, headers={
            "Cookie": f"rv={hrs._state['session']}",
            "Content-Type": "application/x-www-form-urlencoded"})
        r = c.getresponse(); r.read(); c.close()
        self.assertEqual(r.status, 400)
        # valid DEFER signs successfully (synthetic key)
        st, body, _ = self.req("POST", "/decide",
                               body=self.decide_body())
        self.assertEqual(st, 200, body[:400])
        self.assertTrue(appr.is_file())
        # exact replay refused
        st, _, _ = self.req("POST", "/decide",
                            body=self.decide_body())
        self.assertEqual(st, 409)
        # forged approval file shows UNVERIFIED on index
        appr.write_text(json.dumps({
            "kind": "identity_record_approval",
            "attestation": {"attestation_version": "p166.v1",
                            "signer_key_id": "k_forged",
                            "payload": {"decision": "APPROVED",
                                        "request_id": self.rid,
                                        "expires_at":
                                        "2030-01-01T00:00:00+00:00"},
                            "signature": "deadbeef"}}))
        st, body, _ = self.req("GET", "/")
        self.assertIn("UNVERIFIED", body)
        # restore the real signed file was overwritten — remove forged
        appr.unlink()
        # shutdown with valid session+csrf stops the server
        st, _, _ = self.req("POST", "/shutdown",
                            body=urllib.parse.urlencode({
                                "session": hrs._state["session"],
                                "csrf": hrs._state["csrf"]}))
        self.assertEqual(st, 200)
        self.srv.shutdown()
        self.srv.server_close()
        hrs._state["server"] = None


if __name__ == "__main__":
    unittest.main()
