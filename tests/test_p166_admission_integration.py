#!/usr/bin/env python3
"""P166 tests — admission integration, eligibility, approvals,
register guard."""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p166 = _load("p166_integration",
             ROOT / "tools" / "p166_admission_integration.py")
p165 = _load("p165_recovery",
             ROOT / "tools" / "p165_identity_recovery.py")
p154 = _load("p154_attestation",
             ROOT / "tools" / "p154_capture_attestation.py")
reg = _load("progress_register_update",
            ROOT / "tools" / "progress_register_update.py")

TEST_KEY = bytes(range(32))
TEST_KEY2 = bytes(range(32, 64))


def _request(rid="req-1", symbol="TEST", field="isin",
             proposed=None, evidence=None):
    proposed = proposed if proposed is not None else \
        {"isin": "NPE046A00000"}
    evidence = evidence if evidence is not None else \
        [{"source": "x", "sha256": "cd" * 32}]
    record_key = {"symbol": symbol, "field": field,
                  "security_id": "999"}
    methodology = "p165.v1"
    esha = p165._sha256_obj({
        "record_key": record_key, "proposed_value": proposed,
        "event_semantics": "test_semantics", "evidence": evidence,
        "methodology_version": methodology})
    return {
        "request_id": rid,
        "record_key": record_key,
        "event_semantics": "test_semantics",
        "proposed_value": proposed,
        "methodology_version": methodology,
        "evidence_sha256": esha,
        "evidence": evidence,
    }


class ApprovalFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        ev = self.tmp / "evidence"
        ev.mkdir()
        with open(ev / p166.MASTER_CSV.split("/")[-1], "w",
                  newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["security_id", "symbol", "isin"])
            w.writerow(["999", "TEST", "NPE046A00000"])
        # operator keyring OUTSIDE the repo (tmp dir qualifies)
        self.keyring_path = self.tmp / "keyring.json"
        self.keyring_path.write_text(json.dumps({"keys": [{
            "key_id": p154.key_id(TEST_KEY),
            "key_hex": TEST_KEY.hex()}]}))
        self.keyring = p166._p156().load_keyring(str(self.keyring_path))
        self.root = self.tmp
        self.req = _request()

    def _payload(self, **over):
        exp = p166.expected_approval(self.req, self.root)
        p = {
            "decision": "APPROVED",
            "request_id": exp["request_id"],
            "request_sha256": exp["request_sha256"],
            "record_key": exp["record_key"],
            "proposed_value_sha256": exp["proposed_value_sha256"],
            "original_value_sha256": exp["original_value_sha256"],
            "methodology_version": exp["methodology_version"],
            "submitted_by": exp["submitted_by"],
            "effective_dates": {"isin_effective": "unknown"},
            "restrictions": ["no_retrospective_assignment"],
            "source_hashes": {},
            "reviewer": "independent-reviewer-1",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "verified against pinned capture",
        }
        p.update(over)
        return p

    def _approval(self, payload=None, key=TEST_KEY, **over):
        payload = payload if payload is not None else self._payload()
        payload.update(over)
        return {
            "kind": p166.IDENTITY_APPROVAL_KIND,
            "attestation": {
                "attestation_version": p166.APPROVAL_ATTEST_VERSION,
                "signer_key_id": p154.key_id(key),
                "payload": payload,
                "signature": p154.sign(payload, key),
            },
        }

    def _write_approval(self, approval):
        d = self.root / p166.IDENTITY_APPROVALS_DIR
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{self.req['request_id']}.json").write_text(
            json.dumps(approval))

    def _verify(self):
        return p166.verify_identity_approval(self.root, self.req,
                                             self.keyring)

    def test_missing_approval_blocked(self):
        v = self._verify()
        self.assertEqual(v["state"], "BLOCKED_APPROVAL")
        self.assertTrue(any("missing_or_unreadable" in e
                            for e in v["errors"]))

    def test_valid_attested_approval_verifies(self):
        self._write_approval(self._approval())
        v = self._verify()
        self.assertEqual(v["errors"], [])
        self.assertEqual(v["state"], "APPROVED")
        self.assertEqual(v["signer_key_id"], p154.key_id(TEST_KEY))

    def test_unsigned_approval_rejected(self):
        # legacy flat approval without attestation must NOT verify
        self._write_approval({"kind": p166.IDENTITY_APPROVAL_KIND,
                              "decision": "APPROVED",
                              "reviewer": "independent-reviewer-1"})
        v = self._verify()
        self.assertIn("unsigned_approval_not_accepted", v["errors"])

    def test_missing_keyring_fails_closed(self):
        self._write_approval(self._approval())
        v = p166.verify_identity_approval(self.root, self.req, {})
        self.assertIn("key_unavailable", v["errors"])
        self.assertEqual(v["state"], "KEY_UNAVAILABLE")

    def test_unknown_signer_rejected(self):
        doc = self._approval()
        doc["attestation"]["signer_key_id"] = "k_" + "0" * 16
        self._write_approval(doc)
        v = self._verify()
        self.assertIn("unknown_signer", v["errors"])
        self.assertEqual(v["state"], "UNKNOWN_SIGNER")

    def test_forged_signature_rejected(self):
        doc = self._approval()
        doc["attestation"]["signature"] = "hmac-sha256:" + "f" * 64
        self._write_approval(doc)
        v = self._verify()
        self.assertIn("invalid_signature_forged_or_altered", v["errors"])

    def test_signed_payload_tamper_rejected(self):
        # alter signed payload without re-signing -> signature mismatch
        doc = self._approval()
        doc["attestation"]["payload"]["proposed_value_sha256"] = "ff" * 32
        self._write_approval(doc)
        v = self._verify()
        self.assertTrue(any("invalid_signature" in e
                            for e in v["errors"]))

    def test_stale_request_hash_rejected(self):
        # sign a payload bound to a DIFFERENT request hash
        p = self._payload(request_sha256="ff" * 32)
        self._write_approval(self._approval(payload=p))
        v = self._verify()
        self.assertIn("request_sha256_mismatch_stale_approval",
                      v["errors"])

    def test_altered_identity_rejected(self):
        p = self._payload(record_key={"symbol": "OTHER", "field": "isin",
                                      "security_id": "999"})
        self._write_approval(self._approval(payload=p))
        v = self._verify()
        self.assertIn("record_key_mismatch_altered_identity",
                      v["errors"])

    def test_unauthorized_self_approval_rejected(self):
        self._write_approval(self._approval(reviewer="agent3"))
        v = self._verify()
        self.assertIn("unauthorized_reviewer_self_approval",
                      v["errors"])

    def test_reviewer_equals_submitter_rejected(self):
        self._write_approval(self._approval(
            reviewer="p165_pipeline", submitted_by="p165_pipeline"))
        v = self._verify()
        self.assertTrue(any("self_approval" in e or "equals_submitter"
                            in e for e in v["errors"]))

    def test_incomplete_approval_rejected(self):
        p = self._payload()
        del p["effective_dates"]
        del p["restrictions"]
        self._write_approval(self._approval(payload=p))
        v = self._verify()
        self.assertIn("missing_binding_field:effective_dates",
                      v["errors"])
        self.assertIn("missing_binding_field:restrictions",
                      v["errors"])

    def test_revoked_approval_rejected(self):
        self._write_approval(self._approval())
        (self.root / "evidence" /
         "identity_approval_revocations.json").write_text(json.dumps({
            "kind": "identity_approval_revocations",
            "revocations": [{"request_id": self.req["request_id"],
                             "reason": "evidence withdrawn",
                             "revoked_by": "operator",
                             "revoked_at": "2026-12-01T00:00:00Z"}]}))
        v = self._verify()
        self.assertTrue(any("approval_revoked" in e
                            for e in v["errors"]))

    def test_source_hash_verified_and_mismatch_rejected(self):
        # real repo file hash -> verifies; wrong hash -> rejected
        real = self.root / "evidence" / "src.bin"
        real.write_bytes(b"payload-bytes")
        import hashlib
        good = hashlib.sha256(b"payload-bytes").hexdigest()
        p = self._payload(source_hashes={
            "src": {"path": "evidence/src.bin", "sha256": good}})
        self._write_approval(self._approval(payload=p))
        self.assertEqual(self._verify()["errors"], [])
        p2 = self._payload(source_hashes={
            "src": {"path": "evidence/src.bin",
                    "sha256": "00" * 32}})
        self._write_approval(self._approval(payload=p2))
        v = self._verify()
        self.assertIn("source_artifact_hash_mismatch:src", v["errors"])

    def test_template_never_verifies(self):
        exp = p166.expected_approval(self.req, self.root)
        payload = {"decision": "PENDING_REVIEW",
                   **{k: exp[k] for k in
                      ("request_id", "request_sha256", "record_key",
                       "proposed_value_sha256", "original_value_sha256",
                       "methodology_version", "submitted_by")},
                   "effective_dates": {}, "restrictions": [],
                   "source_hashes": {}, "reviewer": "",
                   "decided_at": "", "rationale": ""}
        self._write_approval(self._approval(payload=payload))
        v = self._verify()
        self.assertEqual(v["state"], "BLOCKED_APPROVAL")


class EligibilityTests(unittest.TestCase):
    def test_isin_is_evidence_incomplete_not_ready(self):
        req = _request(field="isin",
                       evidence=[{"source": "s", "sha256": "ab" * 32}])
        c = p166.classify_request(req, p165)
        self.assertEqual(c["eligibility_class"], "EVIDENCE_INCOMPLETE")
        self.assertIn("no_retrospective_identity_assignment",
                      c["restrictions"])

    def test_page_evidence_is_review_ready(self):
        req = _request(field="listing_on_nepse",
                       evidence=[{"page": 1, "excerpt": "listed on NEPSE"}])
        c = p166.classify_request(req, p165)
        self.assertEqual(c["eligibility_class"], "REVIEW_READY")

    def test_dependency_blocked(self):
        req = _request(symbol="ALICL",
                       field="share_trading_commencement",
                       evidence=[{"page": 1, "excerpt": "x"}])
        c = p166.classify_request(req, p165)
        self.assertEqual(c["eligibility_class"], "DEPENDENCY_BLOCKED")

    def test_integrity_failure_blocks_readiness(self):
        req = _request(field="listing_on_nepse",
                       evidence=[{"page": 1, "excerpt": "x"}])
        req["methodology_version"] = "bogus.v0"
        c = p166.classify_request(req, p165)
        self.assertFalse(c["integrity_valid"])
        self.assertNotEqual(c["eligibility_class"], "REVIEW_READY")


class ReconcileTests(unittest.TestCase):
    def test_all_33_staged_accounted(self):
        r = p166.build_reconcile(ROOT)
        self.assertEqual(r["staged_rows_total"], 33)
        self.assertEqual(r["requests_total"], 30)
        self.assertEqual(sum(r["disposition_counts"].values()), 33)
        excluded = [d for d in r["staged_dispositions"]
                    if d["disposition"] == "EXCLUDED_NO_REQUEST"]
        self.assertEqual({d["symbol"] for d in excluded},
                         {"BPCL", "CBBL", "MNBBL", "SADBL"})
        self.assertEqual(len(r["request_only"]), 1)
        self.assertEqual(r["request_only"][0]["field"],
                         "successor_share_listing")

    def test_deterministic(self):
        a = p166.build_reconcile(ROOT)
        b = p166.build_reconcile(ROOT)
        strip = lambda d: {k: v for k, v in d.items()
                           if k != "generated_at"}
        self.assertEqual(strip(a), strip(b))


class HandoffTests(unittest.TestCase):
    def test_agent2_states_include_excluded(self):
        e = p166.build_eligibility(ROOT)
        r = p166.build_reconcile(ROOT)
        h = p166.build_handoff(ROOT, e, r)
        states = h["agent2_admission_states"]["records"]
        self.assertEqual(len(states), 34)  # 30 requests + 4 excluded
        blocked = [s for s in states
                   if s["admission_state"] == "DEPENDENCY_BLOCKED"]
        self.assertGreaterEqual(len(blocked), 6)

    def test_agent6_isin_reference_only(self):
        e = p166.build_eligibility(ROOT)
        h = p166.build_handoff(ROOT, e)
        refs = h["agent6_identity_references"]["references"]
        self.assertEqual(len(refs), 27)
        for ref in refs:
            self.assertIn("no_historical_isin_continuity_claim",
                          ref["restrictions"])
            self.assertTrue(ref["isin"].startswith("NPE"))


class ManifestTests(unittest.TestCase):
    def test_manifest_binds_sources_and_zero_release(self):
        e = p166.build_eligibility(ROOT)
        a = p166.build_approvals(ROOT)
        m = p166.build_manifests(ROOT, e, a)
        self.assertEqual(m["manifest_version"], "p166.manifest.v1")
        self.assertTrue(all(s["sha256"] for s in m["source_artifacts"]))
        self.assertEqual(m["counts"]["released"], 0)
        self.assertEqual(m["admitted_records"], 0)
        self.assertTrue(all(not r["admitted"] for r in m["records"]))


class Agent1VerificationTests(unittest.TestCase):
    def test_verify_agent1_bindings_synthetic(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            tmp, ignore_errors=True))
        p = tmp / "reqs.json"
        key = ["360", "2015-01-01", "raw"]
        good = p166._sha256_obj({"kind": "release_record", "key": key})
        # compute via release_gate for authenticity
        import importlib.util as iu
        spec = iu.spec_from_file_location(
            "rg", ROOT / "tools" / "release_gate.py")
        rg = iu.module_from_spec(spec)
        spec.loader.exec_module(rg)
        good = rg.record_sha256(key)
        doc = {"artifact": "test", "approval_contract": "p150.approval.v1",
               "methodology_version": "p314.v1",
               "requests": [
                   {"gap_id": "g1",
                    "release_gate_binding": {"key": key,
                                             "record_sha256": good}},
                   {"gap_id": "g2",
                    "release_gate_binding": {"key": ["1", "2020-01-01",
                                                   "raw"],
                                             "record_sha256": "bad"}}]}
        p.write_text(json.dumps(doc))
        r = p166.verify_agent1_bindings(p)
        self.assertEqual(r["requests_total"], 2)
        self.assertEqual(r["bindings_checked"], 2)
        self.assertEqual(r["mismatch_count"], 1)
        self.assertFalse(r["verified"])
        self.assertEqual(r["record_sha256_mismatches"], ["g2"])


class Agent8InterfaceTests(unittest.TestCase):
    def test_empty_fail_closed_view(self):
        e = p166.build_eligibility(ROOT)
        a = p166.build_approvals(ROOT, {})
        m = p166.build_manifests(ROOT, e, a)
        i = p166.build_agent8_interface(ROOT, m)
        view = i["release_admission_view"]
        self.assertEqual(view["kind"], "release_admission")
        self.assertEqual(view["admitted"], 0)
        self.assertEqual(view["keys"], [])
        self.assertEqual(i["admitted_records"], 0)


class RegisterGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.reg = self.tmp / "REGISTER.md"
        self.reg.write_text("## old entry one\nbody1\n\n"
                            "## old entry two\nbody2\n")

    def test_prepend_preserves_all_headers(self):
        for i in range(3):
            reg.prepend(self.reg, f"## new entry {i}\nbody\n")
        text = self.reg.read_text()
        for h in ("## old entry one", "## old entry two",
                  "## new entry 0", "## new entry 1", "## new entry 2"):
            self.assertIn(h, text)
        # newest first
        self.assertLess(text.index("## new entry 2"),
                        text.index("## old entry one"))

    def test_expect_sha256_mismatch_refused(self):
        before = self.reg.read_bytes()
        with self.assertRaises(ValueError):
            reg.prepend(self.reg, "## x\ny\n",
                        expect_sha256="ff" * 32)
        self.assertEqual(self.reg.read_bytes(), before)

    def test_empty_entry_refused(self):
        with self.assertRaises(ValueError):
            reg.prepend(self.reg, "   \n")

    def test_idempotent_noop(self):
        reg.prepend(self.reg, "## dup entry\nbody\n")
        sha1 = reg.sha256_bytes(self.reg.read_bytes())
        r = reg.prepend(self.reg, "## dup entry\nbody\n")
        self.assertEqual(r["status"], "already_present")
        self.assertEqual(sha1, r["sha256_after"])

    def test_concurrent_preps_safe(self):
        import threading
        errors = []

        def worker(i):
            try:
                reg.prepend(self.reg, f"## concurrent {i}\nbody\n")
            except Exception as e:  # noqa
                errors.append(e)
        ts = [threading.Thread(target=worker, args=(i,))
              for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        text = self.reg.read_text()
        for i in range(8):
            self.assertIn(f"## concurrent {i}", text)
        self.assertIn("## old entry one", text)

    def test_verify_reports_structure(self):
        v = reg.verify(self.reg)
        self.assertTrue(v["ok"])
        self.assertEqual(v["entry_headers"], 2)

    def test_baseline_and_historical_verification(self):
        b = reg.make_baseline(self.reg)
        self.assertEqual(b["entry_header_count"], 2)
        # prepend a new entry; baseline headers must all survive
        reg.prepend(self.reg, "## newer entry\nbody\n")
        v = reg.verify(self.reg, b)
        self.assertTrue(v["ok"])
        self.assertEqual(v["missing_baseline_headers"], [])
        # simulate history loss: rewrite file without an old header
        self.reg.write_text("## newer entry\nbody\n")
        v2 = reg.verify(self.reg, b)
        self.assertFalse(v2["ok"])
        self.assertIn("## old entry one", v2["missing_baseline_headers"])

    def test_expect_head_guard(self):
        # not a git worktree -> expect-head must refuse
        with self.assertRaises(ValueError):
            reg.prepend(self.reg, "## x\ny\n",
                        expect_head="0" * 40)
        # wrong sha inside a real worktree also refuses
        real = ROOT / "docs" / "P166_ADMISSION_INTEGRATION_AND_RELEASE_READINESS.md"
        regfile = real.parent / "_tmp_register_test.md"
        regfile.write_text("## a\nx\n")
        self.addCleanup(lambda: (regfile.unlink(missing_ok=True), Path(str(regfile)+".lock").unlink(missing_ok=True)))
        with self.assertRaises(ValueError):
            reg.prepend(regfile, "## b\ny\n", expect_head="0" * 40)
        # correct head succeeds
        head = reg._git_head(ROOT)
        r = reg.prepend(regfile, "## b\ny\n", expect_head=head)
        self.assertEqual(r["status"], "prepended")


if __name__ == "__main__":
    unittest.main()
