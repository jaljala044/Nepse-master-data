"""AGENT 10 L5 — approval security qualification (N35).

Adversarial approval-security tests against Agent 8 PR #74 @6ce240a7
(vendored byte-identical under tests/vendor_agent8_6ce240a7/tools/).
Synthetic keys only, isolated temp environments; no real owner
approvals are created or requested.

Cases:
  wrong signing key / expired approval / replayed approval /
  modified evidence after approval / approval for wrong record /
  cross-environment signature reuse / revoked key / partial approval /
  conflicting approvals / unauthorized activation.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent
# reuse the round-4 gate harness, retargeted at the L5 vendor snapshot
import test_agent10_authenticated_gate as G  # noqa: E402

VENDOR = REPO / "tests" / "vendor_agent8_6ce240a7" / "tools"
G.VENDOR = VENDOR
G.GATE = VENDOR / "release_gate.py"
G.SIGN = VENDOR / "operator_sign.py"
CANON = VENDOR / "canonical_release.py"


def _p154():
    spec = importlib.util.spec_from_file_location(
        "p154_l5", VENDOR / "p154_capture_attestation.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _key_id(key_path: Path) -> str:
    return "k_" + hashlib.sha256(
        bytes.fromhex(key_path.read_text().strip())).hexdigest()[:16]


def _envelope(kind, payload, key_path):
    return {"kind": kind, "attestation": {
        "attestation_version": "p166.v1",
        "signer_key_id": _key_id(key_path),
        "payload": payload,
        "signature": _p154().sign(
            payload, bytes.fromhex(key_path.read_text().strip()))}}


class ApprovalSecurityL5Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.env = G.GateEnv(Path(self._tmp.name))
        self.env.request()

    def _latest_request(self):
        reqs = sorted(self.env.ev.glob("release_gate_request_*.json"))
        return json.loads(reqs[-1].read_text())

    # 1. wrong signing key ----------------------------------------------
    def test_wrong_signing_key_rejected(self):
        ring_a, key_a = self.env.keygen()
        p = self.env.sign_gate(ring_a, key_a)
        self.assertEqual(p.returncode, 0, p.stderr)
        # a second, unrelated keypair whose keyring does NOT contain
        # the signing key
        keys2 = Path(self._tmp.name) / "keys2"
        keys2.mkdir()
        p = G._run(G.SIGN, "keygen", "--out-dir", keys2,
                   "--signer", "intruder",
                   "--scope", "release_gate_approval")
        self.assertEqual(p.returncode, 0, p.stderr)
        ring_b = keys2 / "keyring.json"
        out = json.loads(self.env.apply(ring_b).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("unknown_signer_key_id", out["errors"])

    # 2. expired approval ------------------------------------------------
    def test_expired_approval_rejected(self):
        ring, key = self.env.keygen()
        req = self._latest_request()
        payload = {
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "synthetic",
            "decided_at": (datetime.now(timezone.utc)
                           - timedelta(hours=2)).isoformat(),
            "rationale": "expired",
            "expires_at": (datetime.now(timezone.utc)
                           - timedelta(hours=1)).isoformat(),
        }
        self.env.approval_path().write_text(json.dumps(
            _envelope("release_gate_approval", payload, key)) + "\n")
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("approval_expired", out["errors"])

    # 3. replayed approval -----------------------------------------------
    def test_replayed_approval_rejected(self):
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # mutate the tier report and re-request -> new request sha;
        # the previously signed approval must not replay onto it
        tiers_path = self.env.ev / "exception_admission_tiers_synth.json"
        tiers = json.loads(tiers_path.read_text())
        tiers["records"][0]["synthetic"] = False
        tiers_path.write_text(json.dumps(tiers, indent=2) + "\n")
        self.env.request()
        req2 = self._latest_request()
        self.assertNotEqual(req2["tier_report_sha256"],
                            self._request_sha_of_first())
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertTrue(any("request_sha256_mismatch" in e
                            for e in out["errors"]), out["errors"])

    def _request_sha_of_first(self):
        reqs = sorted(self.env.ev.glob("release_gate_request_*.json"))
        # first request file (oldest name sorts first only if stamped;
        # fall back to comparing against stored approval payload)
        doc = json.loads(self.env.approval_path().read_text())
        return doc["attestation"]["payload"]["request_sha256"]

    # 4. modified evidence after approval ---------------------------------
    def test_modified_evidence_after_approval_rejected(self):
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        tiers_path = self.env.ev / "exception_admission_tiers_synth.json"
        tiers_path.write_bytes(tiers_path.read_bytes() + b" ")
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertTrue(any("tier_report_hash_changed" in e
                            for e in out["errors"]), out["errors"])

    # 5. approval for the wrong record ------------------------------------
    def test_gate_approval_wrong_request_binding_rejected(self):
        ring, key = self.env.keygen()
        req = self._latest_request()
        payload = {
            "decision": "APPROVED",
            "request_sha256": "0" * 64,  # binds a different request
            "methodology_version": "release_gate.v1",
            "reviewer": "synthetic",
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "wrong binding",
            "expires_at": (datetime.now(timezone.utc)
                           + timedelta(days=1)).isoformat(),
        }
        self.env.approval_path().write_text(json.dumps(
            _envelope("release_gate_approval", payload, key)) + "\n")
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("request_sha256_mismatch", out["errors"])

    # 6. cross-environment signature reuse ---------------------------------
    def test_cross_environment_reuse_rejected(self):
        ring_a, key_a = self.env.keygen()
        p = self.env.sign_gate(ring_a, key_a)
        self.assertEqual(p.returncode, 0, p.stderr)
        approval_bytes = self.env.approval_path().read_bytes()
        # second, independent environment with its own request
        tmp2 = Path(tempfile.mkdtemp(prefix="a10l5_env2_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp2,
                                                            True))
        env2 = G.GateEnv(tmp2)
        # give env2 a DIFFERENT tier report so its request sha differs
        t2 = env2.ev / "exception_admission_tiers_synth.json"
        doc2 = json.loads(t2.read_text())
        doc2["records"].append(dict(doc2["records"][0],
                                    key=["SYN999", "2026-01-09", "raw"],
                                    security_id="SYN999",
                                    trade_date="2026-01-09"))
        doc2["reviewed"] = 4
        doc2["tiers"]["A_VERIFIED_PENDING_RELEASE"] = 4
        t2.write_text(json.dumps(doc2, indent=2) + "\n")
        env2.request()
        (env2.approval_path()).write_bytes(approval_bytes)
        # same keyring (same operator) — signature verifies, binding fails
        out = json.loads(env2.apply(ring_a).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertTrue(any("request_sha256_mismatch" in e
                            for e in out["errors"]), out["errors"])

    # 7. revoked key --------------------------------------------------------
    def test_revoked_key_rejected(self):
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # operator removes the key from the external keyring
        doc = json.loads(ring.read_text())
        doc["keys"] = [k for k in doc["keys"]
                       if k["key_id"] != _key_id(key)]
        ring.write_text(json.dumps(doc))
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        # empty ring -> fail-closed as absent; non-empty ring lacking
        # the signer -> unknown_signer_key_id. Both reject.
        self.assertTrue(
            "unknown_signer_key_id" in out["errors"] or
            "operator_keyring_absent" in out["errors"], out["errors"])
        # payload-level revocation must also reject a fresh valid
        # signature bound to the same payload
        doc2 = json.loads(self.env.approval_path().read_text())
        payload = doc2["attestation"]["payload"]
        psha = hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest()
        (self.env.ev / "release_gate_revocations.json").write_text(
            json.dumps({"revoked_payload_sha256": [psha]}) + "\n")
        keys3 = Path(self._tmp.name) / "keys3"
        keys3.mkdir()
        p = G._run(G.SIGN, "keygen", "--out-dir", keys3,
                   "--signer", "synthetic-owner-2",
                   "--scope", "release_gate_approval")
        self.assertEqual(p.returncode, 0, p.stderr)
        ring3 = keys3 / "keyring.json"
        out = json.loads(self.env.apply(ring3).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("approval_revoked", out["errors"])

    # 8. partial approval ---------------------------------------------------
    def test_partial_approval_releases_only_signed_records(self):
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # derive record hashes via the gate module directly
        sys.path.insert(0, str(VENDOR))
        import release_gate as rg
        req = self._latest_request()
        tiers = json.loads(
            (self.env.ev / req["tier_report"]).read_text())
        report = rg._report(tiers)
        records, errs = rg._tier_a_records(self.env.root, req, report)
        self.assertEqual(errs, [])
        tier_sha = req["tier_report_sha256"]
        # approve ONLY the first record
        rec = records[0]
        rsha = rg.record_sha256(rec["key"])
        esha = rg.record_evidence_sha256(rec, req, tier_sha)
        p = G._run(G.SIGN, "sign-record", "--root", self.env.root,
                   "--key-file", key, "--keyring", ring,
                   "--reviewer", "synthetic", "--rationale", "partial",
                   "--expires-at", G.GateEnv._future_expiry(),
                   "--record-sha256", rsha,
                   "--evidence-sha256", esha,
                   "--request-sha256", tier_sha)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        summ = json.loads(self.env.apply_records(ring).stdout)
        doc = json.loads(
            (self.env.ev / "release_record_admission_synth.json")
            .read_text())
        self.assertEqual(doc["admitted"], 1)
        states = [d["state"] for d in doc["records"]]
        self.assertEqual(states.count("RELEASED"), 1)
        self.assertEqual(states.count("BLOCKED_APPROVAL"), 2)

    # 9. conflicting approvals ----------------------------------------------
    def test_conflicting_decision_does_not_silently_override(self):
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # sign a REJECT decision for the gate — must NOT displace the
        # existing APPROVE artifact nor admit anything by itself
        p = G._run(G.SIGN, "sign-gate", "--root", self.env.root,
                   "--key-file", key, "--keyring", ring,
                   "--reviewer", "synthetic", "--rationale", "reject",
                   "--decision", "REJECT",
                   "--expires-at", G.GateEnv._future_expiry())
        # REJECT writes an operator_decisions artifact; approval stays
        decisions_dir = self.env.ev / "operator_decisions"
        self.assertTrue(decisions_dir.is_dir())
        self.assertTrue(self.env.approval_path().exists())
        out = json.loads(self.env.apply(ring).stdout)
        # existing APPROVE artifact still governs — REJECT artifact
        # alone cannot revoke; revocation requires the revocations file
        self.assertEqual(out["admitted"], 3)

    # 10. unauthorized activation --------------------------------------------
    def test_unauthorized_activation_blocked(self):
        # canonical activate against an empty releases tree fails
        tmp = Path(tempfile.mkdtemp(prefix="a10l5_act_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, True))
        p = G._run(CANON, "--root", tmp, "activate", "rel-x",
                   "--out", tmp / "releases")
        out = _j(p)
        self.assertFalse(out.get("ok", True))


def _j(p):
    try:
        return json.loads(p.stdout)
    except Exception:
        return {"ok": False, "stdout": p.stdout[:500],
                "stderr": p.stderr[:500]}


if __name__ == "__main__":
    unittest.main()
