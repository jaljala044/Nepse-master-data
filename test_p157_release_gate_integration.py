#!/usr/bin/env python3
"""P157 adversarial suite — release-gate evidence enforcement.

Proves the P156 verifier is an enforced boundary inside apply_gate:
attested captures must verify against an operator keyring or release
fails closed; legacy unattested captures stay research-only; forged
manifest claims cannot create trust; approval remains mandatory.
Synthetic fixtures only; test keys are throwaway.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rg = _load("release_gate", ROOT / "tools" / "release_gate.py")
p154 = _load("p154_att", ROOT / "tools" / "p154_capture_attestation.py")
p156 = _load("p156_ver", ROOT / "tools" / "p156_admission_verification.py")

KEY = bytes.fromhex("cc" * 32)
OFFICIAL = "https://nepalstock.com.np/api/x"


class Fixture(unittest.TestCase):
    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self._old_kr = os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        self.addCleanup(lambda: os.environ.__setitem__(
            "NEPSE_OPERATOR_KEYRING", self._old_kr)
            if self._old_kr else os.environ.pop(
                "NEPSE_OPERATOR_KEYRING", None))
        self.root = self.tmp / "repo"
        (self.root / "evidence").mkdir(parents=True)
        tiers = {
            "reviewed": 1, "admitted": 0,
            "tiers": {"A_VERIFIED_PENDING_RELEASE": 1},
            "records": [
                {"key": ["1", "2020-01-01", "raw"], "status": "HOLD",
                 "tier": "A_VERIFIED_PENDING_RELEASE", "reasons": []},
            ],
        }
        self.tiers_path = self.root / "evidence" / "tiers.json"
        self.tiers_path.write_text(json.dumps(tiers))
        rg.build_request(self.tiers_path, "t")
        req = json.loads(
            (self.root / "evidence" / "release_gate_request_t.json")
            .read_text())
        self.request = req
        self.keyfile = self.tmp / "sign.key"
        self.keyfile.write_text(KEY.hex())
        self.kid = p154.key_id(KEY)
        self.keyring = self.tmp / "keyring.json"
        self.keyring.write_text(json.dumps({"keys": [
            {"key_id": self.kid, "key_hex": KEY.hex()}]}))
        self._write_gate_approval(req)
        # capture-side fixtures (outside repo/evidence to keep keyring external)
        self.capdir = self.tmp / "caps" / "batch1" / "fragments"
        self.capdir.mkdir(parents=True)
        (self.capdir / "raw.bin").write_bytes(b"{}")
        self.frag = self.capdir / "cap-1.fetch.json"
        self._write_frag()

    def _write_gate_approval(self, req, **over):
        payload = {
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "rev-1",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "ok",
        }
        payload.update(over)
        (self.root / "evidence" / "release_gate_approval.json").write_text(
            json.dumps({
                "kind": "release_gate_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": self.kid,
                    "payload": payload,
                    "signature": p154.sign(payload, KEY)}}))

    def _write_frag(self, **over):
        rec = {
            "capture_id": "cap-1", "source_authority": "official",
            "request_url": OFFICIAL, "final_url": OFFICIAL,
            "redirects": [OFFICIAL],
            "hops": [{"url": OFFICIAL, "status": 200}],
            "http_status": 200,
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "test",
            "content_type": "application/json",
            "sha256": hashlib.sha256(b"{}").hexdigest(),
            "byte_size": 2, "raw_path": "fragments/raw.bin",
            "document_kind": "floorsheet", "symbol": "NABIL",
        }
        rec.update(over)
        self.frag.write_text(json.dumps(rec))

    def _attest(self):
        args = argparse.Namespace(fragment=str(self.frag),
                                  key_file=str(self.keyfile), out=None)
        assert p154.cmd_attest(args) == 0

    def _apply(self, **kw):
        return rg.apply_gate(self.root, "t",
                             trusted_keys=kw.get("keys", str(self.keyring)),
                             captures_root=kw.get("caps", self.tmp / "caps"))

    def _report(self):
        return json.loads(
            (self.root / "evidence" / "release_admission_t.json")
            .read_text())


class Baseline(Fixture):
    def test_no_captures_still_releases_with_approval(self):
        import shutil
        shutil.rmtree(self.tmp / "caps")
        r = self._apply()
        self.assertEqual(r["admitted"], 1)
        self.assertEqual(r["release_state"], "RELEASED")

    def test_legacy_unattested_does_not_block(self):
        r = self._apply()
        self.assertEqual(r["admitted"], 1, r)
        rep = self._report()
        self.assertEqual(rep["release_state"], "RELEASED")
        self.assertEqual(rep["evidence_verification"]["counts"]
                         .get("DECLARED_UNATTESTED"), 1)

    def test_forged_verified_claim_still_unattested(self):
        self._write_frag(attestation_status="VERIFIED",
                         attestation_sha256="0" * 64)
        r = self._apply()
        self.assertEqual(r["admitted"], 1)
        dec = self._report()["evidence_verification"]["decisions"][0]
        self.assertEqual(dec["state"], "DECLARED_UNATTESTED")
        self.assertEqual(dec["claimed_attestation_status"], "VERIFIED")


class AttestedPath(Fixture):
    def test_valid_attestation_releases(self):
        self._attest()
        r = self._apply()
        self.assertEqual(r["admitted"], 1, r)
        rep = self._report()
        self.assertEqual(rep["release_state"], "RELEASED")
        self.assertIn("evidence_verification", rep)
        self.assertRegex(rep["approval_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(rep["reviewer"], "rev-1")

    def test_attested_no_keyring_blocks(self):
        self._attest()
        r = self._apply(keys=None)
        self.assertEqual(r["admitted"], 0)
        # approval signature cannot be verified without a keyring —
        # fails closed at the approval boundary before captures.
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")
        self.assertFalse((self.root / "evidence" /
                          "release_admission_t.json").exists())

    def test_tampered_attestation_blocks(self):
        self._attest()
        doc = json.loads((self.capdir / "cap-1.attest.json").read_text())
        doc["payload"]["final_url"] = "https://evil.example.com/x"
        (self.capdir / "cap-1.attest.json").write_text(json.dumps(doc))
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_AUTHENTICITY")

    def test_fragment_modified_after_signing_blocks(self):
        self._attest()
        rec = json.loads(self.frag.read_text())
        rec["symbol"] = "FAKE"
        self.frag.write_text(json.dumps(rec))
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_PROVENANCE")

    def test_unknown_signer_after_key_rotation_blocks(self):
        self._attest()
        # rotate: keyring loses the signing key — the gate approval
        # itself can no longer authenticate (unknown signer).
        self.keyring.write_text(json.dumps({"keys": [
            {"key_id": "k_" + "0" * 16, "key_hex": ("dd" * 32)}]}))
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")

    def test_spoofed_url_despite_valid_sig_blocks(self):
        self._write_frag(final_url="https://nepalstock.com.np.evil.com/x")
        self._attest()
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_SOURCE_AUTHORITY")

    def test_raw_bytes_swapped_blocks(self):
        self._attest()
        (self.capdir / "raw.bin").write_bytes(b"forged-bytes")
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_PROVENANCE")

    def test_missing_keyring_file_blocks_when_attested(self):
        self._attest()
        r = self._apply(keys=str(self.tmp / "nonexistent.json"))
        # load_keyring raises -> verify_capture_evidence error path
        self.assertEqual(r["admitted"], 0)

    def test_unverifiable_keyring_path_fails_closed(self):
        self._attest()
        r = rg.apply_gate(self.root, "t",
                          trusted_keys=str(self.tmp / "nope.json"),
                          captures_root=self.tmp / "caps")
        self.assertEqual(r["admitted"], 0)
        self.assertTrue(r["errors"])


class ApprovalStillEnforced(Fixture):
    def test_missing_approval_blocked_before_evidence(self):
        (self.root / "evidence" /
         "release_gate_approval.json").unlink()
        self._attest()
        r = self._apply()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")

    def test_no_request_blocked(self):
        for p in (self.root / "evidence").glob("release_gate_request_*.json"):
            p.unlink()
        r = rg.apply_gate(self.root, "t")
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")

    def test_direct_apply_gate_same_boundary(self):
        # direct function call (bypass CLI) hits identical checks;
        # without a keyring the signed approval cannot authenticate.
        self._attest()
        r = rg.apply_gate(self.root, "t", trusted_keys=None,
                          captures_root=self.tmp / "caps")
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")


if __name__ == "__main__":
    unittest.main()
