#!/usr/bin/env python3
"""P160 adversarial suite — independent audit & replay of P159 releases.

The auditor must recompute every dependency of a reported RELEASED
record; tampering with evidence, approvals, decision logs or the report
itself must surface as INCONSISTENT/INCOMPLETE/UNVERIFIABLE — never
silently VERIFIED. Read-only; synthetic fixtures only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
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
p160 = _load("p160_audit", ROOT / "tools" / "p160_record_admission_audit.py")
p156 = _load("p156_ver", ROOT / "tools" / "p156_admission_verification.py")


class Fixture(unittest.TestCase):
    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.root = self.tmp / "repo"
        (self.root / "evidence" / "record_approvals").mkdir(parents=True)
        self.records = [
            {"key": ["sid-1", "2020-01-01", "raw"], "status": "HOLD",
             "tier": "A_VERIFIED_PENDING_RELEASE", "reasons": []},
            {"key": ["sid-2", "2020-01-02", "raw"], "status": "HOLD",
             "tier": "A_VERIFIED_PENDING_RELEASE",
             "reasons": ["partial evidence"]},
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
        self.request = json.loads(
            (self.root / "evidence" / "release_gate_request_t.json")
            .read_text())
        (self.root / "evidence" / "release_gate_approval.json").write_text(
            json.dumps({
                "kind": "release_gate_approval",
                "request_sha256": self.request["tier_report_sha256"],
                "decision": "APPROVED", "reviewer": "batch",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "ok"}))
        self.caproot = self.tmp / "caps"
        (self.caproot / "b" / "fragments").mkdir(parents=True)
        self.keyring = self.tmp / "keyring.json"
        self.keyring.write_text(json.dumps({"keys": []}))
        # approve record 0 only -> mixed batch
        rec0 = {"key": self.records[0]["key"],
                "tier": self.records[0]["tier"],
                "evidence": self.records[0]}
        rsha = rg.record_sha256(rec0["key"])
        esha = rg.record_evidence_sha256(
            rec0, self.request, self.request["tier_report_sha256"])
        (self.root / "evidence" / "record_approvals" /
         f"{rsha}.json").write_text(json.dumps({
             "kind": "release_record_approval", "record_sha256": rsha,
             "evidence_sha256": esha,
             "request_sha256": self.request["tier_report_sha256"],
             "rule_version": "p159.v1", "decision": "APPROVED",
             "reviewer": "rev-0",
             "decided_at": "2026-12-01T01:00:00+00:00",
             "rationale": "ok"}))
        self.rsha0, self.esha0 = rsha, esha
        res = rg.apply_records(self.root, "t",
                               trusted_keys=str(self.keyring),
                               captures_root=self.caproot)
        assert res["admitted"] == 1, res
        self.report_path = self.root / "evidence" / \
            "release_record_admission_t.json"
        self.report = json.loads(self.report_path.read_text())

    def _audit(self):
        return p160.audit(self.root, str(self.report_path))

    def _replay(self):
        return p160.replay(self.root)

    def _verdict(self, audit, key0):
        for r in audit["records"]:
            if r["key"] and r["key"][0] == key0:
                return r
        return None


class CleanAudit(Fixture):
    def test_fixture_audits_clean(self):
        a = self._audit()
        self.assertEqual(a["global"]["status"], "OK", a["global"])
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "VERIFIED")
        v1 = self._verdict(a, "sid-2")
        self.assertEqual(v1["reported_state"], "BLOCKED_APPROVAL")
        self.assertEqual(a["summary"]["released_verified"], 1)

    def test_replay_reconciles(self):
        r = self._replay()
        self.assertEqual(r["status"], "RECONCILED", r.get("diffs"))
        self.assertEqual(r["admitted_records"], 1)


class EvidenceTampering(Fixture):
    def test_source_evidence_altered_after_release(self):
        # change tiers record reasons -> evidence_sha no longer reproduces
        self.records[0]["reasons"] = ["altered post-release"]
        self.tiers_path.write_text(json.dumps(self.tiers))
        # rebuild request+batch approval to keep chain consistent,
        # then re-run apply_records is NOT needed — audit must catch drift
        rg.build_request(self.tiers_path, "t2")
        req2 = json.loads(
            (self.root / "evidence" / "release_gate_request_t2.json")
            .read_text())
        (self.root / "evidence" / "release_gate_approval.json").write_text(
            json.dumps({
                "kind": "release_gate_approval",
                "request_sha256": req2["tier_report_sha256"],
                "decision": "APPROVED", "reviewer": "batch",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "ok"}))
        # point audit at a report built against t2? simplest: audit old
        # report against mutated evidence -> INCONSISTENT/INCOMPLETE
        a = p160.audit(self.root, str(self.report_path))
        v0 = self._verdict(a, "sid-1")
        self.assertIn(v0["verdict"], ("INCONSISTENT", "UNVERIFIABLE",
                                      "INCOMPLETE"))

    def test_tier_report_tamper_global_failure(self):
        self.tiers["records"][0]["tier"] = "D_QUARANTINED"
        self.tiers_path.write_text(json.dumps(self.tiers))
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        r = self._replay()
        self.assertNotEqual(r["status"], "RECONCILED")


class ApprovalTampering(Fixture):
    def test_approval_artifact_substitution(self):
        # replace approval with one for a different record hash
        appr = self.root / "evidence" / "record_approvals" / \
            f"{self.rsha0}.json"
        doc = json.loads(appr.read_text())
        doc["record_sha256"] = "0" * 64
        appr.write_text(json.dumps(doc))
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "INCONSISTENT")
        self.assertTrue(any("record_sha256_mismatch" in x
                            for x in v0["reasons"]))

    def test_reviewer_or_timestamp_alteration(self):
        appr = self.root / "evidence" / "record_approvals" / \
            f"{self.rsha0}.json"
        doc = json.loads(appr.read_text())
        doc["reviewer"] = "mallory"
        doc["decided_at"] = "2999-01-01T00:00:00+00:00"
        appr.write_text(json.dumps(doc))
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "INCONSISTENT")
        self.assertTrue(any("approval:" in x for x in v0["reasons"]))

    def test_deleted_approval_artifact(self):
        (self.root / "evidence" / "record_approvals" /
         f"{self.rsha0}.json").unlink()
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "INCOMPLETE")
        self.assertTrue(any("approval_artifact_missing" in x
                            for x in v0["reasons"]))

    def test_orphaned_approval_reported(self):
        orphan = self.root / "evidence" / "record_approvals" / \
            (("ab" * 32) + ".json")
        orphan.write_text(json.dumps({
            "kind": "release_record_approval", "record_sha256": "ab" * 32,
            "evidence_sha256": "cd" * 32,
            "request_sha256": "ef" * 32, "rule_version": "p159.v1",
            "decision": "APPROVED", "reviewer": "ghost",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "orphan"}))
        a = self._audit()
        self.assertTrue(any("orphaned_approval_artifact" in p
                            for p in a["global"]["problems"]))


class LogTampering(Fixture):
    def _log_path(self):
        return self.root / "evidence" / "release_record_decisions_t.jsonl"

    def test_deleted_log_entry_detected(self):
        lines = self._log_path().read_text().splitlines()
        # drop the RELEASED record's line
        keep = [l for l in lines
                if json.loads(l).get("state") != "RELEASED"]
        self._log_path().write_text("\n".join(keep) + "\n")
        a = self._audit()
        self.assertTrue(any("released_record_missing_from_log" in p
                            for p in a["global"]["problems"]))

    def test_broken_hash_chain_detected(self):
        lines = [json.loads(l) for l in
                 self._log_path().read_text().splitlines()]
        lines[1]["prev_record_hash"] = "0" * 64
        self._log_path().write_text(
            "\n".join(json.dumps(l, sort_keys=True) for l in lines) + "\n")
        a = self._audit()
        self.assertTrue(any("chain_break" in p or "hash_mismatch" in p
                            for p in a["global"]["problems"]))

    def test_duplicated_log_entry_detected(self):
        lines = self._log_path().read_text().splitlines()
        self._log_path().write_text("\n".join(lines + [lines[0]]) + "\n")
        a = self._audit()
        self.assertTrue(any("duplicate_entry" in p or "chain_break" in p
                            for p in a["global"]["problems"]))


class ReportTampering(Fixture):
    def test_report_state_forged_to_released(self):
        rep = json.loads(self.report_path.read_text())
        for d in rep["records"]:
            if d["key"][0] == "sid-2":
                d["state"] = "RELEASED"
        self.report_path.write_text(json.dumps(rep))
        a = self._audit()
        v1 = self._verdict(a, "sid-2")
        self.assertNotEqual(v1["verdict"], "VERIFIED")

    def test_missing_report_entry(self):
        rep = json.loads(self.report_path.read_text())
        rep["records"] = [d for d in rep["records"]
                          if d["key"][0] != "sid-2"]
        self.report_path.write_text(json.dumps(rep))
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")
        self.assertTrue(any(d["issue"] == "missing_from_report"
                            for d in r["diffs"]))

    def test_duplicate_record_in_report(self):
        rep = json.loads(self.report_path.read_text())
        rep["records"].append(dict(rep["records"][0]))
        self.report_path.write_text(json.dumps(rep))
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertIn("duplicate_record_in_report", v0["reasons"])


class ValidAlongsideInvalid(Fixture):
    def test_valid_record_survives_unrelated_blocked(self):
        a = self._audit()
        self.assertEqual(self._verdict(a, "sid-1")["verdict"], "VERIFIED")
        self.assertEqual(self._verdict(a, "sid-2")["reported_state"],
                         "BLOCKED_APPROVAL")
        r = self._replay()
        self.assertEqual(r["status"], "RECONCILED")

    def test_stale_rule_version_approval_rejected(self):
        appr = self.root / "evidence" / "record_approvals" / \
            f"{self.rsha0}.json"
        doc = json.loads(appr.read_text())
        doc["rule_version"] = "p150.v0"
        appr.write_text(json.dumps(doc))
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "INCONSISTENT")


if __name__ == "__main__":
    unittest.main()
