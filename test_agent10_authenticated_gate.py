"""AGENT 10 — authenticated canonical-admission gate regression tests.

Executes Agent 8's actual p166.v1 attestation verifier (PR #62 head
ce766ce1, vendored byte-identical under tests/vendor_agent8_ce766ce1/)
against synthetic keys only. No real owner approvals are created; all
key material lives in temp dirs outside the repository.

Mandatory cases (round-4 TASK 01):
  missing approval / pending approval / plaintext approval /
  forged signature / expired approval / revoked approval /
  unauthorized signer scope / missing external keyring /
  incorrect record binding / incorrect evidence binding /
  valid synthetic authorization / valid signature on unrelated
  correction.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent
VENDOR = REPO / "tests" / "vendor_agent8_ce766ce1" / "tools"
GATE = VENDOR / "release_gate.py"
SIGN = VENDOR / "operator_sign.py"

TIER_A = "A_VERIFIED_PENDING_RELEASE"


def _run(*args, env=None, check=False):
    e = dict(os.environ)
    e.pop("NEPSE_OPERATOR_KEYRING", None)
    if env:
        e.update(env)
    p = subprocess.run([sys.executable, *[str(a) for a in args]],
                       capture_output=True, text=True, env=e)
    if check and p.returncode != 0:
        raise AssertionError(f"{args} failed: {p.stderr}\n{p.stdout}")
    return p


def _report(n=3):
    recs = []
    for i in range(n):
        recs.append({
            "key": [f"SYN{i:03d}", "2026-01-0%d" % (i + 1), "raw"],
            "tier": TIER_A,
            "security_id": f"SYN{i:03d}",
            "trade_date": "2026-01-0%d" % (i + 1),
            "synthetic": True,
        })
    return {
        "reviewed": n,
        "admitted": 0,
        "tiers": {TIER_A: n},
        "records": recs,
    }


class GateEnv:
    """Fresh synthetic gate environment per test."""

    def __init__(self, tmp: Path):
        self.tmp = Path(tmp)
        self.root = self.tmp / "root"
        self.ev = self.root / "evidence"
        self.ev.mkdir(parents=True)
        (self.ev / "captures").mkdir()
        self.keys = self.tmp / "keys"
        self.keys.mkdir()
        (self.ev / "exception_admission_tiers_synth.json").write_text(
            json.dumps(_report(), indent=2) + "\n")
        self.stamp = "synth"

    def request(self):
        p = _run(GATE, "request", "--root", self.root, "--stamp",
                 self.stamp, "--tiers",
                 self.ev / "exception_admission_tiers_synth.json")
        assert p.returncode == 0, p.stderr + p.stdout
        return json.loads(p.stdout)

    def keygen(self, scope=None):
        args = [SIGN, "keygen", "--out-dir", self.keys,
                "--signer", "synthetic-owner",
                # upstream defect: keygen crashes when --scope omitted
                "--scope", scope or
                "release_gate_approval,release_record_approval,"
                "identity_record_approval,duplicate_admission_policy"]
        p = _run(*args)
        assert p.returncode == 0, p.stderr + p.stdout
        return self.keys / "keyring.json", self.keys / "synthetic-owner.key"

    @staticmethod
    def _future_expiry():
        return (datetime.now(timezone.utc) + timedelta(days=1)
                ).isoformat()

    def sign_gate(self, ring, key, extra=()):
        # A77+: --expires-at is mandatory and must be future-dated
        return _run(SIGN, "sign-gate", "--root", self.root,
                    "--key-file", key, "--keyring", ring,
                    "--reviewer", "synthetic-reviewer",
                    "--rationale", "synthetic regression test",
                    "--expires-at", self._future_expiry(), *extra)

    def apply(self, ring=None):
        args = [GATE, "apply", "--root", self.root, "--stamp",
                self.stamp]
        if ring is not None:
            args += ["--trusted-keys", ring]
        return _run(*args)

    def apply_records(self, ring):
        return _run(GATE, "apply-records", "--root", self.root,
                    "--stamp", self.stamp, "--trusted-keys", ring)

    def approval_path(self):
        return self.ev / "release_gate_approval.json"


class AuthenticatedGateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.env = GateEnv(Path(self._tmp.name))

    # -- negative cases -------------------------------------------------
    def test_missing_approval(self):
        self.env.request()
        ring, key = self.env.keygen()
        p = self.env.apply(ring)
        self.assertEqual(p.returncode, 2)
        out = json.loads(p.stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertTrue(any("approval_unreadable" in e
                            for e in out["errors"]), out["errors"])

    def test_plaintext_approval_rejected(self):
        req = self.env.request()
        # strongest plaintext: decision=APPROVED + correct request sha
        self.env.approval_path().write_text(json.dumps({
            "kind": "release_gate_approval",
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "attacker",
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "forged plaintext",
        }) + "\n")
        ring, _ = self.env.keygen()
        p = self.env.apply(ring)
        out = json.loads(p.stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("unsigned_approval_not_accepted", out["errors"])

    def test_pending_plaintext_approval_rejected(self):
        req = self.env.request()
        self.env.approval_path().write_text(json.dumps({
            "kind": "release_gate_approval",
            "decision": "PENDING",
            "request_sha256": req["tier_report_sha256"],
            "reviewer": "owner",
        }) + "\n")
        ring, _ = self.env.keygen()
        p = self.env.apply(ring)
        out = json.loads(p.stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("unsigned_approval_not_accepted", out["errors"])

    def test_forged_signature(self):
        self.env.request()
        ring, _ = self.env.keygen()
        # envelope referencing the real key id but signed with garbage
        ringdoc = json.loads(ring.read_text())
        kid = ringdoc["keys"][0]["key_id"]
        payload = {
            "decision": "APPROVED",
            "request_sha256": json.loads(
                self.env.ev.glob("release_gate_request_*.json")
                .__iter__().__next__().read_text()
            )["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "forger",
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "rationale": "forged",
        }
        req_sha = hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest()
        self.env.approval_path().write_text(json.dumps({
            "kind": "release_gate_approval",
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": kid,
                "payload": payload,
                "signature": "hmac-sha256:" + "0" * 64,
            },
        }) + "\n")
        p = self.env.apply(ring)
        out = json.loads(p.stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("invalid_signature", out["errors"])

    def test_expired_approval(self):
        self.env.request()
        ring, key = self.env.keygen()
        # A77+ CLI refuses past expiry at sign time; craft the expired
        # envelope directly with the synthetic key to test the VERIFIER
        req = json.loads(sorted(
            self.env.ev.glob("release_gate_request_*.json"))[-1]
            .read_text())
        payload = {
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "synthetic-reviewer",
            "decided_at": (datetime.now(timezone.utc)
                           - timedelta(hours=2)).isoformat(),
            "rationale": "expired synthetic approval",
            "expires_at": (datetime.now(timezone.utc)
                           - timedelta(hours=1)).isoformat(),
        }
        sys.path.insert(0, str(VENDOR))
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "p154", VENDOR / "p154_capture_attestation.py")
        p154 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(p154)
        key_bytes = bytes.fromhex(key.read_text().strip())
        import hashlib as _hl
        kid = "k_" + _hl.sha256(key_bytes).hexdigest()[:16]
        self.env.approval_path().write_text(json.dumps({
            "kind": "release_gate_approval",
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": kid,
                "payload": payload,
                "signature": p154.sign(payload, key_bytes),
            },
        }) + "\n")
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("approval_expired", out["errors"])

    def test_revoked_approval(self):
        self.env.request()
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # revoke by signed-payload sha256 (canonical form used by gate)
        doc = json.loads(self.env.approval_path().read_text())
        payload = doc["attestation"]["payload"]
        psha = hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest()
        (self.env.ev / "release_gate_revocations.json").write_text(
            json.dumps({"revoked_payload_sha256": [psha]}) + "\n")
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("approval_revoked", out["errors"])

    def test_unauthorized_signer_scope(self):
        self.env.request()
        # key scoped ONLY for record approvals may not sign the gate
        ring, key = self.env.keygen(
            scope="release_record_approval")
        p = self.env.sign_gate(ring, key)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(self.env.approval_path().exists())

    def test_missing_keyring(self):
        self.env.request()
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        self.assertEqual(p.returncode, 0, p.stderr)
        # apply without --trusted-keys and no env var -> fail closed
        out = json.loads(self.env.apply().stdout)
        self.assertEqual(out["admitted"], 0)
        self.assertIn("operator_keyring_absent", out["errors"])

    # -- record-level binding -------------------------------------------
    def _signed_gate(self):
        self.env.request()
        ring, key = self.env.keygen()
        p = self.env.sign_gate(ring, key)
        assert p.returncode == 0, p.stderr
        return ring, key

    def _record_hashes(self, ring):
        """Derive record/evidence/request shas exactly as the gate does."""
        sys.path.insert(0, str(VENDOR))
        import release_gate as rg
        reqs = sorted(self.env.ev.glob("release_gate_request_*.json"))
        request = json.loads(reqs[-1].read_text())
        tiers = json.loads(
            (self.env.ev / request["tier_report"]).read_text())
        report = rg._report(tiers)
        recs, errs = rg._tier_a_records(self.env.root, request, report)
        self.assertEqual(errs, [])
        out = []
        tier_sha = request["tier_report_sha256"]
        for rec in recs:
            rsha = rg.record_sha256(rec["key"])
            esha = rg.record_evidence_sha256(rec, request, tier_sha)
            out.append((rec, rsha, esha,
                        request["tier_report_sha256"]))
        return out

    def _sign_record(self, ring, key, rsha, esha, req_sha):
        return _run(SIGN, "sign-record", "--root", self.env.root,
                    "--key-file", key, "--keyring", ring,
                    "--reviewer", "synthetic-reviewer",
                    "--rationale", "synthetic record approval",
                    "--expires-at", GateEnv._future_expiry(),
                    "--record-sha256", rsha,
                    "--evidence-sha256", esha,
                    "--request-sha256", req_sha)

    def test_valid_signature_on_unrelated_correction_rejected(self):
        """A correctly-signed record approval placed under a different
        record's filename must not release that record."""
        ring, key = self._signed_gate()
        recs = self._record_hashes(ring)
        rec_a, rsha_a, esha_a, req_sha = recs[0]
        rec_b = recs[1][0]
        rsha_b = recs[1][1]
        # sign approval for record A ...
        p = self._sign_record(ring, key, rsha_a, esha_a, req_sha)
        self.assertEqual(p.returncode, 0, p.stderr)
        # ... then copy it to record B's approval slot
        src = (self.env.ev / "record_approvals" / f"{rsha_a}.json")
        dst = self.env.ev / "record_approvals" / f"{rsha_b}.json"
        dst.write_text(src.read_text())
        summ = json.loads(self.env.apply_records(ring).stdout)
        self.assertEqual(summ["errors"], [])
        doc = json.loads(
            (self.env.ev / "release_record_admission_synth.json")
            .read_text())
        bdec = next(d for d in doc["records"]
                    if d["record_sha256"] == rsha_b)
        self.assertEqual(bdec["state"], "BLOCKED_APPROVAL")
        self.assertIn("record_sha256_mismatch", bdec["reasons"])
        # record A's genuine approval still releases exactly record A
        adec = next(d for d in doc["records"]
                    if d["record_sha256"] == rsha_a)
        self.assertEqual(adec["state"], "RELEASED")
        self.assertEqual(doc["admitted"], 1)

    def test_incorrect_evidence_binding_rejected(self):
        ring, key = self._signed_gate()
        recs = self._record_hashes(ring)
        _, rsha, _, req_sha = recs[0]
        # approval binds a DIFFERENT evidence hash than the record's
        p = self._sign_record(ring, key, rsha, "0" * 64, req_sha)
        self.assertEqual(p.returncode, 0, p.stderr)
        summ = json.loads(self.env.apply_records(ring).stdout)
        self.assertEqual(summ["errors"], [])
        doc = json.loads(
            (self.env.ev / "release_record_admission_synth.json")
            .read_text())
        d0 = next(d for d in doc["records"]
                  if d["record_sha256"] == rsha)
        self.assertEqual(d0["state"], "BLOCKED_APPROVAL")
        self.assertIn("evidence_sha256_mismatch_stale_approval",
                      d0["reasons"])
        self.assertEqual(doc["admitted"], 0)

    # -- positive synthetic case -----------------------------------------
    def test_valid_synthetic_authorization(self):
        ring, key = self._signed_gate()
        out = json.loads(self.env.apply(ring).stdout)
        self.assertEqual(out.get("errors"), [])
        self.assertEqual(out["admitted"], 3)
        self.assertEqual(out["release_state"], "RELEASED")

    def test_valid_synthetic_per_record_authorization(self):
        ring, key = self._signed_gate()
        for rec, rsha, esha, req_sha in self._record_hashes(ring):
            p = self._sign_record(ring, key, rsha, esha, req_sha)
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        summ = json.loads(self.env.apply_records(ring).stdout)
        self.assertEqual(summ["errors"], [])
        doc = json.loads(
            (self.env.ev / "release_record_admission_synth.json")
            .read_text())
        self.assertEqual(doc["admitted"], 3)
        states = {d["state"] for d in doc["records"]}
        self.assertEqual(states, {"RELEASED"})


if __name__ == "__main__":
    unittest.main()
