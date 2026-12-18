import json
import os
import tempfile
import unittest
from pathlib import Path

from tools import release_gate
from tools import p154_capture_attestation as p154

KEY = bytes.fromhex("ab" * 32)


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "evidence").mkdir()
        tiers = {
            "reviewed": 3, "admitted": 0,
            "tiers": {"A_VERIFIED_PENDING_RELEASE": 1, "D_QUARANTINED": 2},
            "records": [
                {"key": ["1", "2020-01-01", "raw"], "status": "HOLD",
                 "tier": "A_VERIFIED_PENDING_RELEASE", "reasons": []},
                {"key": ["2", "2020-01-02", "raw"], "status": "HOLD",
                 "tier": "D_QUARANTINED", "reasons": ["invalid_ohlcv"]},
                {"key": ["3", "2020-01-03", "raw"], "status": "HOLD",
                 "tier": "D_QUARANTINED", "reasons": ["invalid_ohlcv"]},
            ],
        }
        self.tiers_path = self.root / "evidence" / "exception_admission_tiers_t.json"
        self.tiers_path.write_text(json.dumps(tiers))
        self.kid = p154.key_id(KEY)
        self.keyring = self.root / "keyring.json"
        self.keyring.write_text(json.dumps({"keys": [
            {"key_id": self.kid, "key_hex": KEY.hex()}]}))
        self._old_env = os.environ.get("NEPSE_OPERATOR_KEYRING")
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.keyring)

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        else:
            os.environ["NEPSE_OPERATOR_KEYRING"] = self._old_env
        self.tmp.cleanup()

    def _request(self):
        release_gate.build_request(self.tiers_path, "t")
        return json.loads((self.root / "evidence" / "release_gate_request_t.json").read_text())

    def _approve(self, request, sign=True, **over):
        payload = {
            "decision": "APPROVED",
            "request_sha256": request["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "independent-reviewer",
            "decided_at": "2026-11-29T00:00:00+00:00",
            "rationale": "evidence reviewed",
        }
        payload.update(over)
        if sign:
            approval = {
                "kind": "release_gate_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": self.kid,
                    "payload": payload,
                    "signature": p154.sign(payload, KEY),
                },
            }
        else:
            approval = {"kind": "release_gate_approval", **payload}
        (self.root / "evidence" / "release_gate_approval.json").write_text(json.dumps(approval))
        return approval

    def test_no_approval_admits_zero(self):
        self._request()
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        self.assertTrue(result["errors"])

    def test_valid_approval_admits_only_tier_a(self):
        request = self._request()
        self._approve(request)
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 1, result)
        out = json.loads((self.root / "evidence" / "release_admission_t.json").read_text())
        self.assertEqual(out["keys"], [["1", "2020-01-01", "raw"]])

    def test_plaintext_approval_rejected(self):
        # A70-A: APPROVED + reviewer + matching hashes but NO signature
        request = self._request()
        self._approve(request, sign=False)
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        self.assertTrue(any("unsigned" in e or "attestation" in e
                            for e in result["errors"]))

    def test_wrong_request_hash_rejected(self):
        request = self._request()
        self._approve(request, request_sha256="0" * 64)
        self.assertEqual(release_gate.apply_gate(self.root, "t")["admitted"], 0)

    def test_forged_signature_rejected(self):
        request = self._request()
        self._approve(request)
        p = self.root / "evidence" / "release_gate_approval.json"
        doc = json.loads(p.read_text())
        doc["attestation"]["signature"] = "hmac-sha256:" + "0" * 64
        p.write_text(json.dumps(doc))
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        self.assertTrue(any("invalid_signature" in e
                            for e in result["errors"]))

    def test_rejected_decision_admits_zero(self):
        request = self._request()
        self._approve(request, decision="REJECTED")
        self.assertEqual(release_gate.apply_gate(self.root, "t")["admitted"], 0)

    def test_missing_reviewer_admits_zero(self):
        request = self._request()
        self._approve(request, reviewer="")
        self.assertEqual(release_gate.apply_gate(self.root, "t")["admitted"], 0)

    def test_expired_approval_admits_zero(self):
        request = self._request()
        self._approve(request, expires_at="2020-01-01T00:00:00+00:00")
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        self.assertTrue(any("expired" in e for e in result["errors"]))

    def test_missing_keyring_admits_zero(self):
        request = self._request()
        self._approve(request)
        os.environ.pop("NEPSE_OPERATOR_KEYRING")
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(self.keyring)

    def test_aggregate_tiers_uses_bound_assignments(self):
        # Aggregate-only tiers doc (no records) + per-set assignment CSV:
        # the request must bind the assignment file and apply derives
        # tier-A keys from it.
        import csv, io
        tiers = {"report": {"reviewed": 2, "admitted": 0,
                            "tiers": {"A_VERIFIED_PENDING_RELEASE": 1, "D_QUARANTINED": 1}}}
        self.tiers_path.write_text(json.dumps(tiers))
        assign = self.root / "evidence" / "admission_tier_assignments_set_t.csv"
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["candidate_set", "symbol", "trade_date", "security_id",
                    "price_basis", "tier", "reasons"])
        w.writerow(["set", "AAA", "2020-01-01", "sid-1", "raw",
                    "A_VERIFIED_PENDING_RELEASE", ""])
        w.writerow(["set", "BBB", "2020-01-02", "sid-2", "raw",
                    "D_QUARANTINED", "invalid_ohlcv"])
        assign.write_text(buf.getvalue())
        request = self._request()
        self.assertEqual(len(request["tier_assignments"]), 1)
        self._approve(request)
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 1, result)
        out = json.loads((self.root / "evidence" / "release_admission_t.json").read_text())
        self.assertEqual(out["keys"], [["sid-1", "2020-01-01", "raw"]])

    def test_tampered_assignment_rejected(self):
        import csv, io
        tiers = {"report": {"reviewed": 1, "admitted": 0,
                            "tiers": {"A_VERIFIED_PENDING_RELEASE": 1}}}
        self.tiers_path.write_text(json.dumps(tiers))
        assign = self.root / "evidence" / "admission_tier_assignments_set_t.csv"
        assign.write_text("candidate_set,symbol,trade_date,security_id,price_basis,tier,reasons\n"
                          "set,AAA,2020-01-01,sid-1,raw,A_VERIFIED_PENDING_RELEASE,\n")
        request = self._request()
        self._approve(request)
        assign.write_text(assign.read_text() + "set,CCC,2020-01-03,sid-3,raw,A_VERIFIED_PENDING_RELEASE,\n")
        result = release_gate.apply_gate(self.root, "t")
        self.assertEqual(result["admitted"], 0)
        self.assertTrue(any("assignment_hash_mismatch" in e for e in result["errors"]))


if __name__ == "__main__":
    unittest.main()
