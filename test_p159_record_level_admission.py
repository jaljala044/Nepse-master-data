#!/usr/bin/env python3
"""P159 adversarial suite — record-level admission isolation.

Proves: per-record evidence+approval binding, mixed-batch isolation,
stale-approval invalidation, duplicate-key blocking, capture-failure
isolation vs shared trust-config failure, and no bypass via CLI/direct
API. Synthetic fixtures only.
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

KEY = bytes.fromhex("ee" * 32)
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
        (self.root / "evidence" / "record_approvals").mkdir(parents=True)
        self.records = [
            {"key": ["sid-1", "2020-01-01", "raw"], "status": "HOLD",
             "tier": "A_VERIFIED_PENDING_RELEASE", "reasons": []},
            {"key": ["sid-2", "2020-01-02", "raw"], "status": "HOLD",
             "tier": "A_VERIFIED_PENDING_RELEASE", "reasons": []},
            {"key": ["sid-3", "2020-01-03", "raw"], "status": "HOLD",
             "tier": "D_QUARANTINED", "reasons": ["invalid_ohlcv"]},
        ]
        self.tiers = {"reviewed": 3, "admitted": 0,
                      "tiers": {"A_VERIFIED_PENDING_RELEASE": 2,
                                "D_QUARANTINED": 1},
                      "records": self.records}
        self.tiers_path = self.root / "evidence" / "tiers.json"
        self.tiers_path.write_text(json.dumps(self.tiers))
        rg.build_request(self.tiers_path, "t")
        req = json.loads(
            (self.root / "evidence" / "release_gate_request_t.json")
            .read_text())
        self.request = req
        # captures dir (empty by default)
        self.caproot = self.tmp / "caps"
        (self.caproot / "b" / "fragments").mkdir(parents=True)
        self.keyring = self.tmp / "keyring.json"
        self.keyfile = self.tmp / "sign.key"
        self.keyfile.write_text(KEY.hex())
        self.kid = p154.key_id(KEY)
        self.keyring.write_text(json.dumps({"keys": [
            {"key_id": self.kid, "key_hex": KEY.hex()}]}))
        self._write_gate_approval(req)

    def _gate_payload(self, req, **over):
        payload = {
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "batch-reviewer",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "batch scope approved",
        }
        payload.update(over)
        return payload

    def _write_gate_approval(self, req, sign=True, **over):
        payload = self._gate_payload(req, **over)
        if sign:
            doc = {"kind": "release_gate_approval",
                   "attestation": {
                       "attestation_version": "p166.v1",
                       "signer_key_id": self.kid,
                       "payload": payload,
                       "signature": p154.sign(payload, KEY)}}
        else:
            doc = {"kind": "release_gate_approval", **payload}
        (self.root / "evidence" / "release_gate_approval.json") \
            .write_text(json.dumps(doc))

    def _record_ctx(self, idx=0):
        rec = {"key": self.records[idx]["key"],
               "tier": self.records[idx]["tier"],
               "evidence": self.records[idx]}
        rsha = rg.record_sha256(rec["key"])
        esha = rg.record_evidence_sha256(rec, self.request,
                                         self.request["tier_report_sha256"])
        return rec, rsha, esha

    def _approve_record(self, idx=0, sign=True, **over):
        rec, rsha, esha = self._record_ctx(idx)
        payload = {
            "record_sha256": rsha,
            "evidence_sha256": esha,
            "request_sha256": self.request["tier_report_sha256"],
            "rule_version": "p159.v1",
            "decision": "APPROVED",
            "reviewer": f"reviewer-{idx}",
            "decided_at": "2026-12-01T01:00:00+00:00",
            "rationale": "record evidence reviewed",
        }
        payload.update(over)
        if sign:
            doc = {"kind": "release_record_approval",
                   "attestation": {
                       "attestation_version": "p166.v1",
                       "signer_key_id": self.kid,
                       "payload": payload,
                       "signature": p154.sign(payload, KEY)}}
        else:
            doc = {"kind": "release_record_approval", **payload}
        (self.root / "evidence" / "record_approvals" /
         f"{rsha}.json").write_text(json.dumps(doc))
        return rsha, esha

    def _apply_records(self, **kw):
        return rg.apply_records(
            self.root, "t",
            trusted_keys=kw.get("keys", str(self.keyring)),
            captures_root=kw.get("caps", self.caproot))

    def _report(self):
        return json.loads(
            (self.root / "evidence" /
             "release_record_admission_t.json").read_text())


class MixedBatch(Fixture):
    def test_partial_batch_only_approved_releases(self):
        self._approve_record(0)
        r = self._apply_records()
        self.assertEqual(r["admitted"], 1, r)
        rep = self._report()
        self.assertEqual(rep["counts"]["candidates"], 2)
        self.assertEqual(rep["counts"]["released"], 1)
        self.assertEqual(rep["counts"]["blocked_approval"], 1)
        states = {tuple(d["key"]): d["state"] for d in rep["records"]}
        self.assertEqual(states[("sid-1", "2020-01-01", "raw")], "RELEASED")
        self.assertEqual(states[("sid-2", "2020-01-02", "raw")],
                         "BLOCKED_APPROVAL")
        # tier-D record is not a candidate at all
        self.assertNotIn(("sid-3", "2020-01-03", "raw"), states)
        self.assertEqual(rep["counts"]["non_candidate_tiers"]
                         .get("D_QUARANTINED"), 1)

    def test_no_record_approvals_releases_zero(self):
        r = self._apply_records()
        self.assertEqual(r["admitted"], 0)
        rep = self._report()
        self.assertEqual(rep["release_state"], "ELIGIBLE_FOR_HUMAN_REVIEW")
        self.assertTrue(all(d["state"] == "BLOCKED_APPROVAL"
                            for d in rep["records"]))

    def test_batch_approval_alone_does_not_release_records(self):
        # batch approval exists but no per-record approvals -> 0
        r = self._apply_records()
        self.assertEqual(r["admitted"], 0)

    def test_both_records_approved_releases_both(self):
        self._approve_record(0)
        self._approve_record(1)
        r = self._apply_records()
        self.assertEqual(r["admitted"], 2)


class BindingAndStaleness(Fixture):
    def test_stale_approval_after_evidence_change(self):
        rsha, esha = self._approve_record(0)
        # evidence changes (record reasons edited) -> new evidence hash
        self.records[0]["reasons"] = ["new_evidence"]
        self.tiers_path.write_text(json.dumps(self.tiers))
        # rebuild request so hash chain stays consistent, then re-approve?
        # No: stale means approval's evidence_sha no longer matches.
        # Rebuild request+batch approval to isolate evidence staleness:
        rg.build_request(self.tiers_path, "t2")
        req2 = json.loads(
            (self.root / "evidence" / "release_gate_request_t2.json")
            .read_text())
        self._write_gate_approval(req2)
        # record approval still references OLD request/evidence -> stale
        r = rg.apply_records(self.root, "t2",
                             trusted_keys=str(self.keyring),
                             captures_root=self.caproot)
        rep = json.loads(
            (self.root / "evidence" / "release_record_admission_t2.json")
            .read_text())
        d0 = [d for d in rep["records"]
              if d["key"][0] == "sid-1"][0]
        self.assertEqual(d0["state"], "BLOCKED_APPROVAL")
        self.assertTrue(any("request_sha256_mismatch" in x
                            or "evidence_sha256_mismatch" in x
                            for x in d0["reasons"]))

    def test_tier_report_tamper_blocks_everything(self):
        self._approve_record(0)
        # tamper tiers AFTER request was built
        self.tiers["records"][0]["reasons"] = ["tampered"]
        self.tiers_path.write_text(json.dumps(self.tiers))
        r = self._apply_records()
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_PROVENANCE")
        self.assertIn("tier_report_hash_changed_since_request",
                      str(r["errors"]))

    def test_replayed_approval_wrong_record(self):
        rsha1, _ = self._approve_record(0)
        # copy record-0's approval file under record-1's name
        rec1, rsha2, _ = self._record_ctx(1)
        src = (self.root / "evidence" / "record_approvals" /
               f"{rsha1}.json")
        dst = self.root / "evidence" / "record_approvals" / \
            f"{rsha2}.json"
        dst.write_text(src.read_text())
        r = self._apply_records()
        rep = self._report()
        d1 = [d for d in rep["records"]
              if d["key"][0] == "sid-2"][0]
        self.assertEqual(d1["state"], "BLOCKED_APPROVAL")
        self.assertTrue(any("record_sha256_mismatch" in x
                            for x in d1["reasons"]))

    def test_duplicate_record_keys_blocked(self):
        dup = dict(self.records[1])
        self.tiers["records"].append(dup)
        self.tiers_path.write_text(json.dumps(self.tiers))
        rg.build_request(self.tiers_path, "t3")
        req3 = json.loads(
            (self.root / "evidence" / "release_gate_request_t3.json")
            .read_text())
        self._write_gate_approval(req3, reviewer="r",
                                  rationale="ok")
        # approve the duplicated key once — both copies must still block
        rec_dup = {"key": dup["key"], "tier": dup["tier"],
                   "evidence": dup}
        rsha = rg.record_sha256(dup["key"])
        esha = rg.record_evidence_sha256(
            rec_dup, req3, req3["tier_report_sha256"])
        payload = {
            "record_sha256": rsha, "evidence_sha256": esha,
            "request_sha256": req3["tier_report_sha256"],
            "rule_version": "p159.v1", "decision": "APPROVED",
            "reviewer": "r", "decided_at": "2026-12-01T01:00:00+00:00",
            "rationale": "ok"}
        (self.root / "evidence" / "record_approvals" /
         f"{rsha}.json").write_text(json.dumps({
             "kind": "release_record_approval",
             "attestation": {
                 "attestation_version": "p166.v1",
                 "signer_key_id": self.kid,
                 "payload": payload,
                 "signature": p154.sign(payload, KEY)}}))
        r = rg.apply_records(self.root, "t3",
                             trusted_keys=str(self.keyring),
                             captures_root=self.caproot)
        rep = json.loads(
            (self.root / "evidence" /
             "release_record_admission_t3.json").read_text())
        dup_decisions = [d for d in rep["records"]
                         if d["key"] == dup["key"]]
        self.assertEqual(len(dup_decisions), 2)
        self.assertTrue(all(d["state"] == "BLOCKED_PROVENANCE"
                            and "duplicate_record_key" in d["reasons"]
                            for d in dup_decisions))

    def test_malformed_record_approval_fails_closed(self):
        self._approve_record(0, decision="REJECTED")
        r = self._apply_records()
        rep = self._report()
        d0 = [d for d in rep["records"]
              if d["key"][0] == "sid-1"][0]
        self.assertEqual(d0["state"], "BLOCKED_APPROVAL")

    def test_missing_reviewer_or_future_date_blocked(self):
        self._approve_record(0, reviewer="")
        self._approve_record(1, decided_at="2999-01-01T00:00:00+00:00")
        self._apply_records()
        rep = self._report()
        self.assertTrue(all(d["state"] == "BLOCKED_APPROVAL"
                            for d in rep["records"]))


class CaptureIsolation(Fixture):
    def _add_bad_capture(self):
        fragdir = self.caproot / "b" / "fragments"
        (fragdir / "raw.bin").write_bytes(b"{}")
        frag = fragdir / "cap-x.fetch.json"
        frag.write_text(json.dumps({
            "capture_id": "cap-x", "source_authority": "official",
            "request_url": OFFICIAL, "final_url": OFFICIAL,
            "http_status": 200,
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "t", "content_type": "application/json",
            "sha256": hashlib.sha256(b"{}").hexdigest(), "byte_size": 2,
            "raw_path": "fragments/raw.bin"}))
        attest = fragdir / "cap-x.attest.json"
        attest.write_text(json.dumps({"attestation_version": "p154.v1",
                                      "payload": {}, "signature": "bad"}))
        return frag

    def test_bad_capture_isolated_records_still_release(self):
        self._approve_record(0)
        self._approve_record(1)
        self._add_bad_capture()
        r = self._apply_records()
        rep = self._report()
        # record decisions unaffected; capture reported as blocked evidence
        self.assertEqual(rep["counts"]["released"], 2)
        ce_counts = rep["capture_evidence"]["counts"]
        self.assertEqual(
            ce_counts.get("INVALID_ATTESTATION", 0)
            + ce_counts.get("UNKNOWN_SIGNER", 0), 1)
        self.assertEqual(rep["capture_evidence"]["blocked"][0]
                         ["capture_id"], "cap-x")

    def test_corrupt_keyring_fails_globally(self):
        self._approve_record(0)
        bad_kr = self.tmp / "badkr.json"
        bad_kr.write_text("{corrupt")
        r = self._apply_records(keys=str(bad_kr))
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_AUTHENTICITY")

    def test_missing_keyring_with_attested_capture(self):
        self._approve_record(0)
        self._add_bad_capture()
        # no keyring at all -> the signed gate approval itself cannot
        # authenticate; apply-records fails closed before any record
        # decision (approval boundary precedes capture isolation).
        r = self._apply_records(keys=None)
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_APPROVAL")


class EntryPoints(Fixture):
    def test_cli_apply_records_path(self):
        self._approve_record(0)
        import subprocess
        out = subprocess.run(
            [sys.executable, "tools/release_gate.py", "apply-records",
             "--root", str(self.root), "--stamp", "cli",
             "--trusted-keys", str(self.keyring),
             "--captures-root", str(self.caproot)],
            cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr + out.stdout)
        res = json.loads(out.stdout)
        self.assertEqual(res["admitted"], 1)

    def test_batch_apply_still_strict(self):
        # legacy apply path unchanged: bad capture still blocks globally
        fragdir = self.caproot / "b" / "fragments"
        (fragdir / "raw.bin").write_bytes(b"{}")
        frag = fragdir / "cap-y.fetch.json"
        frag.write_text(json.dumps({
            "capture_id": "cap-y", "source_authority": "official",
            "request_url": OFFICIAL, "final_url": OFFICIAL,
            "http_status": 200,
            "retrieved_at": "2026-12-01T00:00:00+00:00",
            "capture_environment": "t", "content_type": "application/json",
            "sha256": hashlib.sha256(b"{}").hexdigest(), "byte_size": 2,
            "raw_path": "fragments/raw.bin"}))
        (fragdir / "cap-y.attest.json").write_text(json.dumps(
            {"attestation_version": "p154.v1", "payload": {},
             "signature": "bad"}))
        r = rg.apply_gate(self.root, "t", trusted_keys=str(self.keyring),
                          captures_root=self.caproot)
        self.assertEqual(r["admitted"], 0)
        self.assertEqual(r["release_state"], "BLOCKED_AUTHENTICITY")


if __name__ == "__main__":
    unittest.main()
