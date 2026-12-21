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
p154 = _load("p154_att", ROOT / "tools" / "p154_capture_attestation.py")

KEY = bytes.fromhex("dd" * 32)


def _envelope(kind, payload, key=KEY):
    return {"kind": kind,
            "attestation": {
                "attestation_version": "p166.v1",
                "signer_key_id": p154.key_id(key),
                "payload": payload,
                "signature": p154.sign(payload, key)}}


def _payload(doc):
    return doc["attestation"]["payload"]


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
        self.kid = p154.key_id(KEY)
        self.keyring = self.tmp / "keyring.json"
        self.keyring.write_text(json.dumps({"keys": [
            {"key_id": self.kid, "key_hex": KEY.hex()}]}))
        self._write_gate_approval(self.request)
        self.caproot = self.tmp / "caps"
        (self.caproot / "b" / "fragments").mkdir(parents=True)
        # approve record 0 only -> mixed batch
        rec0 = {"key": self.records[0]["key"],
                "tier": self.records[0]["tier"],
                "evidence": self.records[0]}
        rsha = rg.record_sha256(rec0["key"])
        esha = rg.record_evidence_sha256(
            rec0, self.request, self.request["tier_report_sha256"])
        self._write_record_approval(rsha, esha, self.request,
                                    reviewer="rev-0")
        self.rsha0, self.esha0 = rsha, esha
        res = rg.apply_records(self.root, "t",
                               trusted_keys=str(self.keyring),
                               captures_root=self.caproot)
        assert res["admitted"] == 1, res
        self.report_path = self.root / "evidence" / \
            "release_record_admission_t.json"
        self.report = json.loads(self.report_path.read_text())

    def _write_gate_approval(self, req, **over):
        payload = {
            "decision": "APPROVED",
            "request_sha256": req["tier_report_sha256"],
            "methodology_version": "release_gate.v1",
            "reviewer": "batch",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "ok",
        }
        payload.update(over)
        (self.root / "evidence" / "release_gate_approval.json") \
            .write_text(json.dumps(_envelope(
                "release_gate_approval", payload)))

    def _write_record_approval(self, rsha, esha, req, **over):
        payload = {
            "record_sha256": rsha, "evidence_sha256": esha,
            "request_sha256": req["tier_report_sha256"],
            "rule_version": "p159.v1", "decision": "APPROVED",
            "reviewer": "rev-x",
            "decided_at": "2026-12-01T01:00:00+00:00",
            "rationale": "ok",
        }
        payload.update(over)
        (self.root / "evidence" / "record_approvals" /
         f"{rsha}.json").write_text(json.dumps(_envelope(
             "release_record_approval", payload)))

    def _audit(self, **kw):
        return p160.audit(self.root, str(self.report_path),
                          trusted_keys=str(self.keyring), **kw)

    def _replay(self, **kw):
        return p160.replay(self.root, trusted_keys=str(self.keyring),
                           **kw)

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
        self._write_gate_approval(req2)
        # point audit at a report built against t2? simplest: audit old
        # report against mutated evidence -> INCONSISTENT/INCOMPLETE
        a = self._audit()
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
        doc["attestation"]["payload"]["record_sha256"] = "0" * 64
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
        doc["attestation"]["payload"]["reviewer"] = "mallory"
        doc["attestation"]["payload"]["decided_at"] = \
            "2999-01-01T00:00:00+00:00"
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
        doc["attestation"]["payload"]["rule_version"] = "p150.v0"
        appr.write_text(json.dumps(doc))
        a = self._audit()
        v0 = self._verdict(a, "sid-1")
        self.assertEqual(v0["verdict"], "INCONSISTENT")


class P161OrphanFailClosed(Fixture):
    """P161.1 — orphaned/malformed/unexpected-kind approvals must fail
    the whole audit closed: non-OK global status, nonzero exit,
    admitted_records=0 — even alongside a valid RELEASED record."""

    def _add_orphan(self, name="ab" * 32, doc=None):
        p = self.root / "evidence" / "record_approvals" / f"{name}.json"
        p.write_text(json.dumps(doc if doc is not None else {
            "kind": "release_record_approval",
            "record_sha256": name, "evidence_sha256": "cd" * 32,
            "request_sha256": "ef" * 32, "rule_version": "p159.v1",
            "decision": "APPROVED", "reviewer": "ghost",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "orphan"}))
        return p

    def test_orphan_with_valid_released_fails_closed(self):
        self._add_orphan()
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        self.assertEqual(a["admitted_records"], 0)
        # the valid record itself still verifies — isolation preserved
        self.assertEqual(self._verdict(a, "sid-1")["verdict"], "VERIFIED")

    def test_unexpected_kind_orphan_fails_closed(self):
        self._add_orphan(doc={"kind": "something_else", "x": 1})
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        self.assertEqual(a["admitted_records"], 0)
        self.assertTrue(any("unexpected_kind" in p
                            for p in a["global"]["problems"]))

    def test_malformed_orphan_fails_closed(self):
        p = self.root / "evidence" / "record_approvals" / ("ef" * 32 + ".json")
        p.write_text("{not json")
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        self.assertEqual(a["admitted_records"], 0)

    def test_cli_exit_nonzero_on_orphan(self):
        self._add_orphan()
        rc = self._cli(["audit", "--root", str(self.root),
                        "--report", str(self.report_path),
                        "--trusted-keys", str(self.keyring)])
        self.assertNotEqual(rc, 0)
        rc = self._cli(["replay", "--root", str(self.root), "--stamp", "t",
                        "--trusted-keys", str(self.keyring)])
        self.assertNotEqual(rc, 0)  # replay also fails closed on orphans

    def _cli(self, argv):
        import contextlib, io
        old = sys.argv
        sys.argv = ["p160"] + argv
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                return p160.main()
        finally:
            sys.argv = old


class P161ReplayStampSelection(Fixture):
    """P161.2 — --stamp selects exactly one report; missing stamp target
    fails clearly; no silent substitution."""

    def _make_second_report(self, stamp="t2", approve_record=None):
        """approve_record=None -> no record approvals -> all BLOCKED."""
        rg.build_request(self.tiers_path, stamp)
        req = json.loads(
            (self.root / "evidence" / f"release_gate_request_{stamp}.json")
            .read_text())
        self._write_gate_approval(req)
        if approve_record is not None:
            rec = {"key": self.records[approve_record]["key"],
                   "tier": self.records[approve_record]["tier"],
                   "evidence": self.records[approve_record]}
            rsha = rg.record_sha256(rec["key"])
            esha = rg.record_evidence_sha256(
                rec, req, req["tier_report_sha256"])
            self._write_record_approval(
                rsha, esha, req, reviewer="rev-x",
                decided_at="2026-12-01T02:00:00+00:00")
        res = rg.apply_records(self.root, stamp,
                               trusted_keys=str(self.keyring),
                               captures_root=self.caproot)
        return self.root / "evidence" / \
            f"release_record_admission_{stamp}.json", res

    def test_stamp_selects_exact_report(self):
        # baseline: stamp t reconciles before t2 exists
        r0 = p160.replay(self.root, "t", trusted_keys=str(self.keyring))
        self.assertEqual(r0["status"], "RECONCILED")
        self.assertTrue(r0["report"].endswith("_t.json"))
        # approvals are evidence-scoped (not stamp-scoped): remove sid-1's
        # approval so t2 yields a genuinely different outcome
        (self.root / "evidence" / "record_approvals" /
         f"{self.rsha0}.json").unlink()
        rep2, res2 = self._make_second_report(stamp="t2",
                                              approve_record=1)
        r2 = p160.replay(self.root, "t2", trusted_keys=str(self.keyring))
        self.assertEqual(r2["status"], "RECONCILED")
        self.assertTrue(r2["report"].endswith("_t2.json"))
        self.assertEqual(r2["admitted_records"], 1)
        # t2 released a different record (sid-2) than t (sid-1)
        a2 = p160.audit(self.root, str(rep2), check_log=True, trusted_keys=str(self.keyring))
        rel = [r for r in a2["records"]
               if r["reported_state"] == "RELEASED"]
        self.assertEqual(rel[0]["key"][0], "sid-2")
        # approvals are evidence-scoped, not stamp-scoped: once sid-2's
        # approval exists, replaying the older t report legitimately
        # diverges (its BLOCKED_APPROVAL is no longer reproducible)
        r1 = p160.replay(self.root, "t", trusted_keys=str(self.keyring))
        self.assertEqual(r1["status"], "DIVERGENT")

    def test_missing_stamp_fails_clearly(self):
        r = p160.replay(self.root, "nonexistent-stamp", trusted_keys=str(self.keyring))
        self.assertEqual(r["status"], "UNVERIFIABLE")
        self.assertEqual(r["admitted_records"], 0)
        self.assertTrue(any("nonexistent-stamp" in p
                            for p in r["problems"]))

    def test_no_substitution_for_missing_stamp(self):
        # report "t" exists; asking for "zzz" must not replay "t"
        r = p160.replay(self.root, "zzz", trusted_keys=str(self.keyring))
        self.assertNotEqual(r.get("report"), str(self.report_path))
        self.assertEqual(r["status"], "UNVERIFIABLE")


class P161ReplayDecisionLog(Fixture):
    """P161.3 — replay independently verifies the decision log; broken,
    missing or inconsistent logs never yield RECONCILED."""

    def _log_path(self, stamp="t"):
        return self.root / "evidence" / \
            f"release_record_decisions_{stamp}.jsonl"

    def test_clean_replay_reconciles(self):
        r = self._replay()
        self.assertEqual(r["status"], "RECONCILED", r.get("diffs"))

    def test_missing_log_is_incomplete_not_reconciled(self):
        self._log_path().unlink()
        r = self._replay()
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertEqual(r["admitted_records"], 0)

    def test_broken_chain_is_divergent(self):
        lines = [json.loads(l) for l in
                 self._log_path().read_text().splitlines()]
        lines[1]["prev_record_hash"] = "0" * 64
        self._log_path().write_text(
            "\n".join(json.dumps(l, sort_keys=True) for l in lines) + "\n")
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")
        self.assertTrue(any(d["issue"] == "decision_log"
                            for d in r["diffs"]))

    def test_unparseable_log_line_is_divergent(self):
        with self._log_path().open("a") as fh:
            fh.write("{corrupt\n")
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")

    def test_duplicate_log_entry_is_divergent(self):
        lines = self._log_path().read_text().splitlines()
        self._log_path().write_text("\n".join(lines + [lines[0]]) + "\n")
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")

    def test_forged_log_state_is_divergent(self):
        lines = [json.loads(l) for l in
                 self._log_path().read_text().splitlines()]
        # flip a non-RELEASED record's logged state to RELEASED and fix
        # its record_hash so the line itself verifies — the three-way
        # state comparison must still catch the lie
        idx = next(i for i, l in enumerate(lines)
                   if l.get("state") != "RELEASED")
        body = dict(lines[idx])
        body["state"] = "RELEASED"
        b = {k: v for k, v in body.items() if k != "record_hash"}
        body["record_hash"] = p156._record_hash(b)
        lines[idx] = body
        self._log_path().write_text(
            "\n".join(json.dumps(l, sort_keys=True) for l in lines) + "\n")
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")
        self.assertTrue(any(d["issue"] in
                            ("decision_log_state_mismatch",
                             "decision_log_report_state_mismatch")
                            for d in r["diffs"]))

    def test_missing_released_coverage_is_divergent(self):
        lines = [l for l in self._log_path().read_text().splitlines()
                 if json.loads(l).get("state") != "RELEASED"]
        self._log_path().write_text("\n".join(lines) + "\n")
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")


class P161ReportRobustness(Fixture):
    """P161 hardening — malformed reports/records cannot exit 0."""

    def test_wrong_kind_report_fails_audit(self):
        rep = json.loads(self.report_path.read_text())
        rep["kind"] = "not_a_release_report"
        self.report_path.write_text(json.dumps(rep))
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        self.assertEqual(a["admitted_records"], 0)

    def test_wrong_kind_report_fails_replay(self):
        rep = json.loads(self.report_path.read_text())
        rep["kind"] = "not_a_release_report"
        self.report_path.write_text(json.dumps(rep))
        r = self._replay()
        self.assertNotEqual(r["status"], "RECONCILED")
        self.assertEqual(r["admitted_records"], 0)

    def test_malformed_record_entry_fails(self):
        rep = json.loads(self.report_path.read_text())
        rep["records"].append("garbage")
        self.report_path.write_text(json.dumps(rep))
        a = self._audit()
        self.assertTrue(any(r["verdict"] == "INCONSISTENT" and
                            "malformed_report_record" in r["reasons"]
                            for r in a["records"]))
        r = self._replay()
        self.assertEqual(r["status"], "DIVERGENT")

    def test_records_not_a_list_fails(self):
        rep = json.loads(self.report_path.read_text())
        rep["records"] = {"oops": True}
        self.report_path.write_text(json.dumps(rep))
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        r = self._replay()
        self.assertNotEqual(r["status"], "RECONCILED")

    def test_global_failure_zeroes_admitted(self):
        # tier tamper -> global INCOMPLETE; admitted must be 0 even if all
        # released records verify
        self.tiers["records"][0]["tier"] = "D_QUARANTINED"
        self.tiers_path.write_text(json.dumps(self.tiers))
        a = self._audit()
        self.assertNotEqual(a["global"]["status"], "OK")
        self.assertEqual(a["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
