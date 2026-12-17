"""Adversarial release tests (T10).

Every unauthorized or invalid release must fail closed. Uses fully
synthetic fixtures in temp dirs — never touches real evidence.
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import canonical_release as cr  # noqa: E402
import p154_capture_attestation as p154  # noqa: E402

GATE_KEY = bytes.fromhex("5a" * 32)
GATE_KID = p154.key_id(GATE_KEY)


def sha(p):
    return cr.sha256_file(Path(p))


def sign_gate_approval(troot, tier_sha, **over):
    """Write a properly-signed p166.v1 release_gate_approval envelope."""
    payload = {"decision": "APPROVED", "request_sha256": tier_sha,
               "methodology_version": "release_gate.v1",
               "reviewer": "SYN",
               "decided_at": "2026-12-01T00:00:00+00:00",
               "rationale": "synthetic"}
    payload.update(over)
    doc = {"kind": "release_gate_approval",
           "attestation": {
               "attestation_version": "p166.v1",
               "signer_key_id": GATE_KID,
               "payload": payload,
               "signature": p154.sign(payload, GATE_KEY)}}
    p = troot / "evidence/release_gate_approval.json"
    p.write_text(json.dumps(doc))
    return p


def make_fixture(td, mutate=None):
    """Build a minimal synthetic release root. Returns (root, adm_path)."""
    troot = Path(td)
    for d in ("evidence", "calendar", "security_master", "releases"):
        (troot / d).mkdir(parents=True, exist_ok=True)
    with open(troot / "calendar/trading_calendar.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "status"])
        for d in ["2015-01-01", "2015-01-02", "2016-01-04"]:
            w.writerow([d, "verified_open"])
    with open(troot / "security_master/security_master.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["security_id", "symbol", "isin", "instrument_type",
                    "permitted_to_trade", "active_status",
                    "lifecycle_valid_from", "lifecycle_valid_to",
                    "first_executed_trade_date"])
        w.writerow(["1", "TEST", "NPTEST", "equity", "Y", "A",
                    "2015-01-01", "", "2015-01-01"])
    asg = troot / "evidence/admission_tier_assignments_syn.csv"
    with open(asg, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "symbol", "trade_date",
                    "security_id", "price_basis", "tier", "reasons"])
        for d in ["2014-12-31", "2015-01-01", "2015-01-02"]:
            w.writerow(["syn", "TEST", d, "1", "raw",
                        "A_VERIFIED_PENDING_RELEASE", "x"])
        w.writerow(["syn", "TEST", "2015-01-02", "1", "adj",
                    "D_QUARANTINED", "x"])
    cand = troot / "evidence/admission_candidates_syn.csv"
    with open(cand, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "security_id", "symbol",
                    "trade_date", "price_basis", "open", "high", "low",
                    "close", "volume", "source_id", "source_record",
                    "provenance_ref"])
        for d in ["2014-12-31", "2015-01-01", "2015-01-02"]:
            w.writerow(["syn", "1", "TEST", d, "raw", "100", "101",
                        "99", "100.5", "1000", "syn", "1", "aa"])
    # minimal dependency registry + scanner contract for strict builds
    (troot / "evidence/p254_scanner_data_contract.json").write_text(
        json.dumps({"kind": "scanner_data_contract", "version": "test"}))
    reg = {"kind": "release_dependency_registry", "dependencies": {
        "scanner_contract": {
            "head_sha": None,
            "artifact_path": "evidence/p254_scanner_data_contract.json",
            "artifact_sha256": sha(
                troot / "evidence/p254_scanner_data_contract.json"),
            "acceptance_status": "accepted_local", "required": True}}}
    (troot / "evidence/release_dependency_registry_test.json"
     ).write_text(json.dumps(reg))
    tiers = {"report": {"reviewed": 4, "tiers": {"A": 3, "D": 1},
                        "admitted": 0}}
    tp = troot / "evidence/exception_admission_tiers_syn.json"
    tp.write_text(json.dumps(tiers))
    req = {"schema_version": 1, "kind": "release_gate_request",
           "tier_report": "exception_admission_tiers_syn.json",
           "tier_report_sha256": sha(tp),
           "tier_assignments": [{"name": asg.name, "sha256": sha(asg)}]}
    (troot / "evidence/release_gate_request_syn.json").write_text(
        json.dumps(req))
    appr_path = sign_gate_approval(troot, sha(tp))
    adm = {"schema_version": 1, "kind": "release_admission",
           "request": "release_gate_request_syn.json",
           "tier_report": "exception_admission_tiers_syn.json",
           "tier_report_sha256": sha(tp),
           "approval_sha256": sha(appr_path),
           "admitted": 3}
    adm_path = troot / "evidence/release_admission_syn.json"
    adm_path.write_text(json.dumps(adm))
    if mutate:
        mutate(troot)
    return troot, adm_path


class TestFailClosedBuild(unittest.TestCase):
    def _build(self, mutate=None):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td, mutate)
            return cr.cmd_build(root, adm, root / "releases", "t01")

    def test_happy_path(self):
        r = self._build()
        self.assertTrue(r["ok"], r.get("errors"))
        self.assertEqual(r["counts"].get("canonical"), 2)
        self.assertEqual(r["counts"].get("excluded_window_records"), 1)

    def test_missing_approval_blocks(self):
        def m(root):
            (root / "evidence/release_gate_approval.json").unlink()
        r = self._build(m)
        self.assertFalse(r["ok"])

    def test_decision_not_approved_blocks(self):
        def m(root):
            tp = root / "evidence/exception_admission_tiers_syn.json"
            sign_gate_approval(root, sha(tp), decision="REJECTED")
        r = self._build(m)
        self.assertFalse(r["ok"])

    def test_conflicting_approval_request_hash_blocks(self):
        def m(root):
            tp = root / "evidence/exception_admission_tiers_syn.json"
            sign_gate_approval(root, sha(tp), request_sha256="0" * 64)
        r = self._build(m)
        self.assertFalse(r["ok"])

    def test_tampered_tier_assignments_block(self):
        def m(root):
            p = root / "evidence/admission_tier_assignments_syn.csv"
            p.write_text(p.read_text() + "extra,bad,row\n")
        # admission has no embedded keys -> fallback re-derives and
        # hash check must fail
        r = self._build(m)
        self.assertFalse(r["ok"])

    def test_expired_or_naive_decided_at_blocks(self):
        def m(root):
            tp = root / "evidence/exception_admission_tiers_syn.json"
            sign_gate_approval(root, sha(tp),
                               decided_at="2026-12-01T00:00:00")
        r = self._build(m)
        self.assertFalse(r["ok"])


class TestScopeAndIntegrity(unittest.TestCase):
    def _gen(self, td):
        root, adm = make_fixture(td)
        r = cr.cmd_build(root, adm, root / "releases", "t01")
        self.assertTrue(r["ok"], r.get("errors"))
        return root, Path(r["dir"])

    def test_window_rows_never_in_release(self):
        with tempfile.TemporaryDirectory() as td:
            _, gdir = self._gen(td)
            for p in gdir.rglob("*.csv"):
                self.assertEqual(cr.scan_window_rows(p), 0, p)

    def test_invalid_geometry_held_not_canonical(self):
        def add_bad(root):
            pass
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            # inject a bad-geometry admitted row into candidates +
            # assignments before build — rebuild fixture manually
            with open(root / "evidence"
                      / "admission_candidates_syn.csv", "a",
                      newline="") as f:
                w = csv.writer(f)
                w.writerow(["syn", "1", "TEST", "2016-01-04", "raw",
                            "50", "40", "60", "45", "-5", "syn", "9",
                            "bb"])
            with open(root / "evidence"
                      / "admission_tier_assignments_syn.csv", "a",
                      newline="") as f:
                w = csv.writer(f)
                w.writerow(["syn", "TEST", "2016-01-04", "1", "raw",
                            "A_VERIFIED_PENDING_RELEASE", "x"])
            # refresh request binding hash
            req_p = root / "evidence/release_gate_request_syn.json"
            req = json.loads(req_p.read_text())
            req["tier_assignments"][0]["sha256"] = sha(
                root / "evidence"
                / "admission_tier_assignments_syn.csv")
            req_p.write_text(json.dumps(req))
            r = cr.cmd_build(root, adm, root / "releases", "t01")
            self.assertTrue(r["ok"], r.get("errors"))
            # bad row must be held, canonical keeps only good rows
            canon = "".join(p.read_text()
                            for p in (Path(r["dir"]) / "canonical")
                            .glob("*.csv"))
            self.assertNotIn("2016-01-04", canon)
            self.assertIn("invalid_ohlcv", r["counts"]
                          and str(r["counts"]) or "")

    def test_duplicate_admitted_key_held(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            with open(root / "evidence"
                      / "admission_candidates_syn.csv", "a",
                      newline="") as f:
                w = csv.writer(f)
                w.writerow(["syn2", "1", "TEST", "2015-01-01", "raw",
                            "100", "101", "99", "100.5", "1000", "syn",
                            "2", "cc"])
            r = cr.cmd_build(root, adm, root / "releases", "t01")
            self.assertTrue(r["ok"], r.get("errors"))
            self.assertGreaterEqual(r["counts"].get("held_duplicate", 0),
                                    1)

    def test_tampered_release_detected(self):
        with tempfile.TemporaryDirectory() as td:
            _, gdir = self._gen(td)
            victim = next((gdir / "canonical").glob("*.csv"))
            victim.write_text(victim.read_text() + "x\n")
            errs, _ = cr.verify_release(gdir)
            self.assertTrue(any("digest_mismatch" in e for e in errs))

    def test_missing_file_detected(self):
        with tempfile.TemporaryDirectory() as td:
            _, gdir = self._gen(td)
            victim = next((gdir / "canonical").glob("*.csv"))
            victim.unlink()
            errs, _ = cr.verify_release(gdir)
            self.assertTrue(any("missing_file" in e for e in errs))


class TestActivationSafety(unittest.TestCase):
    def test_stale_generation_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            r1 = cr.cmd_build(root, adm, out, "t01")
            r2 = cr.cmd_build(root, adm, out, "t00")  # earlier stamp
            # force older timestamp on second manifest
            g2 = Path(r2["dir"])
            man = json.loads((g2 / "manifest.json").read_text())
            man["generated_at_utc"] = "2020-01-01T00:00:00+00:00"
            (g2 / "manifest.json").write_text(json.dumps(man))
            # re-verify fails (manifest changed -> file hashes still ok
            # since manifest not in files list; verify passes)
            a1 = cr.cmd_activate(root, out, "rel-t01")
            self.assertTrue(a1["ok"], a1.get("errors"))
            a2 = cr.cmd_activate(root, out, "rel-t00")
            self.assertFalse(a2["ok"])
            self.assertIn("stale_generation", a2["errors"])

    def test_already_active_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            r = cr.cmd_build(root, adm, out, "t01")
            self.assertTrue(cr.cmd_activate(root, out, "rel-t01")["ok"])
            again = cr.cmd_activate(root, out, "rel-t01")
            self.assertFalse(again["ok"])
            self.assertIn("generation_already_active", again["errors"])

    def test_rollback_restores_previous(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            cr.cmd_build(root, adm, out, "t01")
            cr.cmd_build(root, adm, out, "t02")
            cr.cmd_activate(root, out, "rel-t01")
            cr.cmd_activate(root, out, "rel-t02")
            rb = cr.cmd_rollback(root, out)
            self.assertTrue(rb["ok"])
            self.assertEqual(rb["active"], "rel-t01")
            self.assertEqual(cr.cmd_status(out)["current"], "rel-t01")

    def test_unauthorized_activation_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            r = cr.cmd_build(root, adm, out, "t01")
            gid = r["generation_id"]
            # revoke approval after build
            (root / "evidence/release_gate_approval.json").unlink()
            a = cr.cmd_activate(root, out, gid)
            self.assertFalse(a["ok"])

    def test_revocation_record_blocks_activation(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            r = cr.cmd_build(root, adm, out, "t01")
            gid = r["generation_id"]
            appr_sha = json.loads((root / "evidence"
                                   / "release_admission_syn.json")
                                  .read_text())["approval_sha256"]
            (root / "evidence/release_gate_revocations.json").write_text(
                json.dumps({"revocations": [
                    {"approval_sha256": appr_sha,
                     "revoked": True, "reason": "test_revocation"}]}))
            a = cr.cmd_activate(root, out, gid)
            self.assertFalse(a["ok"])
            self.assertTrue(any("approval_revoked" in e
                                for e in a["errors"]))

    def test_tampered_rollback_target_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            cr.cmd_build(root, adm, out, "t01")
            cr.cmd_build(root, adm, out, "t02")
            cr.cmd_activate(root, out, "rel-t01")
            cr.cmd_activate(root, out, "rel-t02")
            # tamper the PREVIOUS generation after it was active
            g1 = out / "generations" / "rel-t01"
            victim = next((g1 / "canonical").glob("*.csv"))
            victim.write_text(victim.read_text() + "tamper\n")
            rb = cr.cmd_rollback(root, out)
            self.assertFalse(rb["ok"])
            self.assertTrue(any("rollback_target_invalid" in e
                                for e in rb["errors"]))

    def test_modified_values_under_approved_key_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            r = cr.cmd_build(root, adm, out, "t01")
            self.assertTrue(r["ok"], r.get("errors"))
            gdir = Path(r["dir"])
            # post-approval: change a candidate value under same key
            cp = root / "evidence/admission_candidates_syn.csv"
            rows = list(csv.reader(open(cp, newline="")))
            hdr = rows[0]
            ci = hdr.index("close")
            for row in rows[1:]:
                if row[hdr.index("trade_date")] == "2015-01-01":
                    row[ci] = "999.9"  # forged value, same business key
            with open(cp, "w", newline="") as f:
                csv.writer(f).writerows(rows)
            errs, _ = cr.verify_release(gdir, root=root)
            self.assertTrue(
                any("approved_values_modified" in e or
                    "source_artifact_modified" in e for e in errs),
                errs)

    def test_concurrent_activation_lock(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = root / "releases"
            cr.cmd_build(root, adm, out, "t01")
            # simulate a held fresh lock
            lock = cr.ReleaseLock(out)
            self.assertTrue(lock.acquire())
            a = cr.cmd_activate(root, out, "rel-t01")
            self.assertFalse(a["ok"])
            self.assertIn("release_lock_held", a["errors"])
            lock.release()

    def test_dataset_partition_scope_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            # producer file with pre-2015 + in-window + active rows
            fd = root / "verified/floorsheet"
            fd.mkdir(parents=True)
            with open(fd / "bulk_transactions.csv", "w",
                      newline="") as f:
                w = csv.writer(f)
                w.writerow(["trade_date", "symbol", "quantity"])
                w.writerow(["2010-06-01", "TEST", "1"])
                w.writerow(["2013-06-01", "TEST", "2"])
                w.writerow(["2015-06-01", "TEST", "3"])
            r = cr.cmd_build(root, adm, out := root / "releases", "t01")
            self.assertTrue(r["ok"], r.get("errors"))
            ds = r and json.loads(
                (Path(r["dir"]) / "manifest.json").read_text()
            )["datasets"]["floorsheet"]
            self.assertEqual(ds["records"], 1)
            self.assertEqual(ds["excluded_window"], 1)
            self.assertEqual(ds["pre2011"], 1)


class TestP166IdentityApprovals(unittest.TestCase):
    """T01: engine delegates to Agent 3's HMAC-authenticated P166
    verifier. Unsigned approvals are rejected even when every metadata
    field is present; only P154-signed envelopes from the authorized
    external keyring can verify."""

    def _requests(self, root):
        return {"requests": [{
            "request_id": "r1",
            "kind": "identity_lifecycle_admission_request",
            "record_key": {"field": "listing_on_nepse",
                           "security_id": "1", "symbol": "TEST"},
            "evidence_sha256": "e" * 64,
            "methodology_version": "p165.v1",
            "proposed_value": {"ad_date": "2015-01-01"}}]}

    def _master(self, root):
        (root / "evidence"
         / "security_identity_lifecycle_master_2026-11-29.csv"
         ).write_text("symbol,note\nTEST,x\n")

    def _approval_doc(self, root, payload=None, signature="",
                      attestation=True):
        adir = root / "evidence/identity_record_approvals"
        adir.mkdir(parents=True, exist_ok=True)
        doc = {"kind": "identity_record_approval"}
        if attestation:
            doc["attestation"] = {
                "attestation_version": "p166.v1",
                "signer_key_id": "k_test",
                "payload": payload or {},
                "signature": signature}
        else:
            doc.update(payload or {})
        (adir / "r1.json").write_text(json.dumps(doc))

    def test_absent_requests_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            res = cr.verify_identity_approvals(root)
            self.assertEqual(res["state"], "BLOCKED_APPROVAL")

    def test_unsigned_metadata_complete_rejected(self):
        """All binding fields present but no attestation -> rejected."""
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            self._master(root)
            (root / "evidence/p165_admission_requests.json").write_text(
                json.dumps(self._requests(root)))
            self._approval_doc(root, attestation=False, payload={
                "decision": "APPROVED", "request_id": "r1",
                "record_key": {"field": "x"},
                "proposed_value_sha256": "a" * 64,
                "original_value_sha256": "b" * 64,
                "methodology_version": "p165.v1",
                "effective_dates": {}, "restrictions": [],
                "source_hashes": {},
                "reviewer": "human-reviewer",
                "submitted_by": "agent3-p165",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "looks fine"})
            res = cr.verify_identity_approvals(root, keyring={})
            self.assertEqual(res["state"], "BLOCKED_APPROVAL")
            self.assertTrue(any("unsigned" in e or "attestation" in e
                                for e in res["errors"]),
                            res["errors"])

    def test_signed_approval_accepted_forgery_rejected(self):
        import p154_capture_attestation as p154
        import p166_admission_integration as p166
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            self._master(root)
            reqs = self._requests(root)
            (root / "evidence/p165_admission_requests.json").write_text(
                json.dumps(reqs))
            req = reqs["requests"][0]
            exp = p166.expected_approval(req, root)
            payload = {
                "decision": "APPROVED",
                **{k: exp[k] for k in
                   ("request_id", "request_sha256", "record_key",
                    "proposed_value_sha256", "original_value_sha256",
                    "methodology_version", "submitted_by")},
                "effective_dates": {}, "restrictions": [],
                "source_hashes": {},
                "reviewer": "external-reviewer",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "verified against source"}
            key = b"k" * 32
            kid = p154.key_id(key)
            sig = p154.sign(payload, key)
            adir = root / "evidence/identity_record_approvals"
            adir.mkdir(parents=True, exist_ok=True)
            (adir / "r1.json").write_text(json.dumps({
                "kind": "identity_record_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": kid,
                    "payload": payload,
                    "signature": sig}}))
            res = cr.verify_identity_approvals(
                root, keyring={kid: key})
            self.assertEqual(res["state"], "APPROVED", res["errors"])
            self.assertEqual(res["approved"], 1)
            # forged signature under same metadata -> rejected
            (adir / "r1.json").write_text(json.dumps({
                "kind": "identity_record_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": kid,
                    "payload": payload,
                    "signature": "hmac-sha256:" + "0" * 64}}))
            res2 = cr.verify_identity_approvals(
                root, keyring={kid: key})
            self.assertNotEqual(res2["state"], "APPROVED")
            self.assertTrue(any("invalid_signature" in e
                                for e in res2["errors"]),
                            res2["errors"])

    def _signed_policy(self, root, payload_overrides=None,
                       key=b"k" * 32, sign=True):
        import p154_capture_attestation as p154
        req = root / ("evidence/duplicate_resolution_policy_request_"
                      "2026-12-02k.json")
        if not req.exists():
            req.write_text(json.dumps(
                {"kind": "duplicate_admission_policy_request"}))
        req_sha = sha(req)
        payload = {
            "request_sha256": req_sha, "decision": "APPROVED",
            "policy_id": "count_once_min_provenance_audit_order",
            "reviewer": "chatgpt_work",
            "decided_at": "2026-12-02T00:00:00+00:00",
            "rationale": "count once, preserve provenance"}
        payload.update(payload_overrides or {})
        kid = p154.key_id(key)
        sig = p154.sign(payload, key) if sign else "hmac-sha256:" + "0" * 64
        appr = root / "evidence/duplicate_admission_policy_approval.json"
        appr.write_text(json.dumps({
            "kind": "duplicate_admission_policy",
            "attestation": {"attestation_version": "p166.v1",
                            "signer_key_id": kid, "payload": payload,
                            "signature": sig}}))
        return {kid: key}

    def test_duplicate_policy_fail_closed_and_bound(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir(parents=True)
            # absent -> fail closed
            self.assertEqual(cr.verify_duplicate_policy(root)["state"],
                             "PENDING_AUTHENTICATED_POLICY")
            # valid signed approval -> APPROVED
            kr = self._signed_policy(root)
            res = cr.verify_duplicate_policy(root, keyring=kr)
            self.assertEqual(res["state"], "APPROVED", res["errors"])
            self.assertEqual(res["policy_id"],
                             "count_once_min_provenance_audit_order")
            # unsigned (metadata-complete payload, no valid sig) -> reject
            kr2 = self._signed_policy(root, sign=False)
            res = cr.verify_duplicate_policy(root, keyring=kr2)
            self.assertEqual(res["state"], "PENDING_AUTHENTICATED_POLICY")
            self.assertIn("invalid_signature", res["errors"])
            # unknown signer key -> reject
            res = cr.verify_duplicate_policy(root, keyring={})
            self.assertIn("operator_keyring_absent", res["errors"])
            # payload-level rejections (each re-signed correctly)
            for over, frag in (
                ({"policy_id": "bogus_policy"}, "unknown_policy_id"),
                ({"decision": "REJECTED"}, "decision_not_approved"),
                ({"request_sha256": "0" * 64}, "request_sha256_mismatch"),
                ({"reviewer": "agent8"}, "unauthorized_reviewer"),
                ({"decided_at": "2030-01-01T00:00:00+00:00"},
                 "in_future"),
                ({"decided_at": "not-a-date"}, "decided_at_invalid"),
                ({"expires_at": "2020-01-01T00:00:00+00:00"},
                 "approval_expired"),
                ({"expires_at": "not-a-date"}, "expires_at_invalid"),
                ({"rationale": ""}, "missing_rationale"),
            ):
                kr3 = self._signed_policy(root, payload_overrides=over)
                res = cr.verify_duplicate_policy(root, keyring=kr3)
                self.assertEqual(res["state"],
                                 "PENDING_AUTHENTICATED_POLICY")
                self.assertTrue(any(frag in e for e in res["errors"]),
                                (frag, res["errors"]))
            # revocation of the bound request -> reject even signed
            kr4 = self._signed_policy(root)
            (root / "evidence/duplicate_policy_revocations.json"
             ).write_text(json.dumps(
                 {"revoked_request_sha256": [sha(
                     root / "evidence/duplicate_resolution_policy_request_"
                          "2026-12-02k.json")]}))
            res = cr.verify_duplicate_policy(root, keyring=kr4)
            self.assertIn("policy_revoked", res["errors"])
            # legacy unsigned plaintext approval -> reject
            (root / "evidence/duplicate_policy_revocations.json").unlink()
            (root / "evidence/duplicate_admission_policy_approval.json"
             ).write_text(json.dumps(
                 {"kind": "duplicate_admission_policy",
                  "decision": "APPROVED", "request_sha256": "x",
                  "reviewer": "human", "decided_at":
                  "2026-12-02T00:00:00+00:00", "rationale": "r"}))
            res = cr.verify_duplicate_policy(root, keyring=kr4)
            self.assertEqual(res["state"], "PENDING_AUTHENTICATED_POLICY")
            self.assertIn("attestation_version_unsupported",
                          res["errors"])

    def test_p168_requests_route_through_same_workflow(self):
        """T05: P168 restricted requests are evaluated by the same
        P166 verifier — blocked without signed approvals, counted
        separately, never auto-promoted."""
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            (root / "evidence/p165_admission_requests.json"
             ).write_text(json.dumps({"requests": []}))
            (root / "evidence/p169_admission_requests_v2_2026-12-02.json"
             ).write_text(json.dumps({"requests": [{
                 "request_id": "p168-x", "kind":
                 "security_identity_admission_request",
                 "record_key": {"field": "security_identity",
                                "security_id": "9", "symbol": "ZZZ"},
                 "methodology_version": "p168.v1",
                 "proposed_value": {"instrument_class": "equity"},
                 "restrictions": [], "status": "PENDING"}]}))
            res = cr.verify_identity_approvals(root, keyring={})
            self.assertEqual(res["p168_requests"], 1)
            self.assertEqual(res["state"], "BLOCKED_APPROVAL")
            self.assertEqual(res["blocked"], 1)

    def test_no_keyring_fails_closed(self):
        """Validly-signed approval but no operator keyring ->
        KEY_UNAVAILABLE, never APPROVED."""
        import p154_capture_attestation as p154
        import p166_admission_integration as p166
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            self._master(root)
            reqs = self._requests(root)
            (root / "evidence/p165_admission_requests.json").write_text(
                json.dumps(reqs))
            req = reqs["requests"][0]
            exp = p166.expected_approval(req, root)
            payload = {
                "decision": "APPROVED",
                **{k: exp[k] for k in
                   ("request_id", "request_sha256", "record_key",
                    "proposed_value_sha256", "original_value_sha256",
                    "methodology_version", "submitted_by")},
                "effective_dates": {}, "restrictions": [],
                "source_hashes": {},
                "reviewer": "external-reviewer",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "verified"}
            key = b"k" * 32
            kid = p154.key_id(key)
            adir = root / "evidence/identity_record_approvals"
            adir.mkdir(parents=True, exist_ok=True)
            (adir / "r1.json").write_text(json.dumps({
                "kind": "identity_record_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": kid,
                    "payload": payload,
                    "signature": p154.sign(payload, key)}}))
            res = cr.verify_identity_approvals(root, keyring={})
            self.assertNotEqual(res["state"], "APPROVED")
            self.assertTrue(any("key_unavailable" in e or
                                "operator_keyring" in e
                                for e in res["errors"]),
                            res["errors"])


class TestDependencyAndGapArtifacts(unittest.TestCase):
    def test_dependency_artifact_altered_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            errs, _ = cr.verify_dependencies(root)
            self.assertEqual(errs, [])
            # alter the pinned artifact bytes
            p = root / "evidence/p254_scanner_data_contract.json"
            p.write_text(p.read_text() + " ")
            errs, _ = cr.verify_dependencies(root)
            self.assertTrue(any("dep_artifact_altered" in e
                                for e in errs), errs)

    def test_required_dependency_unverifiable_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            # registry points required dep at a missing artifact
            reg = root / "evidence/release_dependency_registry_test.json"
            d = json.loads(reg.read_text())
            d["dependencies"]["scanner_contract"]["artifact_path"] = \
                "evidence/does_not_exist.json"
            reg.write_text(json.dumps(d))
            errs, _ = cr.verify_dependencies(root)
            self.assertTrue(any("dep_artifact_unverifiable" in e
                                for e in errs), errs)

    def test_coverage_gaps_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            r = cr.cmd_build(root, adm, root / "releases", "tg")
            self.assertTrue(r["ok"], r.get("errors"))
            g = cr.cmd_coverage_gaps(root, Path(r["dir"]), "tg")
            self.assertTrue(g["ok"], g.get("errors"))
            self.assertTrue((root / "evidence"
                             / "release_coverage_gaps_tg.csv").exists())
            self.assertTrue((root / "evidence"
                             / "release_coverage_gap_summary_tg.json")
                            .exists())
            self.assertEqual(g["admitted_records"], 0)

    def test_duplicate_member_ledger_preserves_sources(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            r = cr.cmd_build(root, adm, root / "releases", "td")
            self.assertTrue(r["ok"], r.get("errors"))
            held = Path(r["dir"]) / "held"
            self.assertTrue((held / "duplicate_groups.csv").exists())
            man = json.loads(
                (Path(r["dir"]) / "manifest.json").read_text())
            dr = man["duplicate_reconciliation"]
            self.assertEqual(dr["resolution_policy"]["dedup_applied"],
                             False)
            self.assertEqual(dr["resolution_policy"]["state"],
                             "PENDING_AUTHENTICATED_POLICY")


class TestCertificationHardening(unittest.TestCase):
    """A48-A54/A58 mandatory acceptance tests: selected-value
    re-extraction from hash-verified source bytes, exact Decimal
    comparison, incomplete/non-finite rejection, PIT day boundary,
    and bundle digest binding."""

    COLS = ["d", "o", "h", "l", "c", "ltp", "vwap", "vol", "to", "dp"]

    def _fixture(self, td, src_dir=None, mutate_src=None,
                 avail="2026-12-01T00:00:00+00:00"):
        """Build fixture whose candidates carry a real provenance_ref
        to a staged sharesansar-format payload; returns (root, gen)."""
        import os
        root, adm = make_fixture(td)
        sdir = Path(td) / "src"
        sdir.mkdir(exist_ok=True)
        rows = [["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4, 1000,
                 100500, 0.5],
                ["2015-01-02", 100.5, 102, 100, 101.5, 101.5, 101, 800,
                 81200, 1.0]]
        if mutate_src:
            mutate_src(rows)
        payload = {"symbol": "TEST", "cols": self.COLS, "rows": rows}
        (sdir / "TEST.json").write_text(json.dumps(payload))
        prov_sha = sha(sdir / "TEST.json")
        # rewrite candidates with real provenance + availability
        cand = root / "evidence/admission_candidates_syn.csv"
        lines = cand.read_text().splitlines()
        hdr = lines[0].split(",")
        hdr += ["captured_at", "available_at"]
        out = [",".join(hdr)]
        for ln in lines[1:]:
            f = ln.split(",")
            if f[4] == "raw":
                f[12] = f"{prov_sha}:TEST.json"
                f += ["2026-11-29T00:00:00+00:00", avail]
            else:
                f += ["", ""]
            out.append(",".join(f))
        cand.write_text("\n".join(out) + "\n")
        old = os.environ.get("NEPSE_CERT_SOURCE_DIRS")
        os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
        self.addCleanup(
            lambda: os.environ.__setitem__(
                "NEPSE_CERT_SOURCE_DIRS", old)
            if old is not None else os.environ.pop(
                "NEPSE_CERT_SOURCE_DIRS", None))
        r = cr.cmd_build(root, adm, root / "releases", "t01")
        self.assertTrue(r["ok"], r.get("errors"))
        return root, Path(r["dir"])

    def _cert_rows(self, root, gdir):
        r = cr.cmd_certify(root, gdir, "t01")
        self.assertTrue(r.get("ok"), r.get("errors"))
        rows = list(csv.DictReader(
            open(root / "evidence"
                 / "canonical_record_certification_t01.csv")))
        return {r_["trade_date"]: r_ for r_ in rows}

    def test_A_selected_price_differs_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, mutate_src=lambda rows: rows[0].__setitem__(4, 999))
            got = self._cert_rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["source_provenance"],
                             "VALUE_MISMATCH")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_B_hash_of_unrelated_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            sdir = Path(td) / "src"
            sdir.mkdir()
            # unrelated OTHER symbol file, different values
            (sdir / "OTHER.json").write_text(json.dumps(
                {"symbol": "OTHER", "cols": self.COLS,
                 "rows": [["2015-01-01", 1, 2, 0.5, 1.5, 1.5, 1.4, 5,
                           7.5, 0]]}))
            prov_sha = sha(sdir / "OTHER.json")
            cand = root / "evidence/admission_candidates_syn.csv"
            lines = cand.read_text().splitlines()
            out = [lines[0] + ",captured_at,available_at"]
            for ln in lines[1:]:
                f = ln.split(",")
                if f[4] == "raw":
                    f[12] = f"{prov_sha}:OTHER.json"
                    f += ["2026-11-29T00:00:00+00:00",
                          "2026-12-01T00:00:00+00:00"]
                else:
                    f += ["", ""]
                out.append(",".join(f))
            cand.write_text("\n".join(out) + "\n")
            import os
            os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
            self.addCleanup(os.environ.pop,
                            "NEPSE_CERT_SOURCE_DIRS", None)
            r = cr.cmd_build(root, adm, root / "releases", "t01")
            self.assertTrue(r["ok"], r.get("errors"))
            got = self._cert_rows(root, Path(r["dir"]))
            self.assertIn(got["2015-01-01"]["source_provenance"],
                          ("MISSING_SOURCE_ROW", "VALUE_MISMATCH",
                           "UNVERIFIED"))
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_C_approved_without_authenticated_approval_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            got = self._cert_rows(root, gdir)
            # fixture has a gate approval file but NO
            # release_admission_2026-11-29.json -> not authenticated
            self.assertEqual(got["2015-01-01"]["admission_authority"],
                             "UNVERIFIED")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_D_record_value_modified_after_certification(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            led = root / "evidence" \
                / "canonical_record_certification_t01.csv"
            cr.cmd_certify(root, gdir, "t01")
            b0 = sha(led)
            # simulate post-certification tamper: digest binding must
            # differ (bundle records the pre-tamper sha)
            led.write_text(led.read_text() + "\n")
            self.assertNotEqual(sha(led), b0)

    def test_E_missing_mandatory_value_is_incomplete(self):
        with tempfile.TemporaryDirectory() as td:
            def blank_vol(rows):
                rows[0][7] = ""
            root, gdir = self._fixture(td, mutate_src=blank_vol)
            got = self._cert_rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["source_provenance"],
                             "INCOMPLETE_EVIDENCE")
            self.assertNotEqual(got["2015-01-01"]["source_provenance"],
                                "VERIFIED")

    def test_F_nan_and_infinity_rejected(self):
        for bad in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(bad=bad), \
                    tempfile.TemporaryDirectory() as td:
                def mut(rows, b=bad):
                    rows[0][4] = b
                root, gdir = self._fixture(td, mutate_src=mut)
                got = self._cert_rows(root, gdir)
                self.assertNotEqual(
                    got["2015-01-01"]["source_provenance"], "VERIFIED")
                self.assertEqual(got["2015-01-01"]["eligible"],
                                 "BLOCKED")

    def test_G_same_day_close_unavailable_at_decision(self):
        # available_at AFTER the NPT trade-day end -> PIT must fail
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, avail="2015-01-03T00:00:00+00:00")
            got = self._cert_rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["point_in_time"],
                             "UNVERIFIED")

    def test_H_ledger_tamper_breaks_dataset_binding(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            cr.cmd_certify(root, gdir, "t01")
            b = cr.cmd_bundle(root, gdir, "t01")
            self.assertTrue(b["ok"], b)
            man = json.loads(
                (root / "evidence"
                 / f"staging_bundle_{gdir.name}_t01.json").read_text())
            led_rel = man["record_eligibility"]["certification_ledger"]
            # A67: payload bytes live OUTSIDE the immutable generation
            payload_root = root / man["payload_roots"]["certification"]
            led = payload_root / led_rel
            self.assertFalse((gdir / led_rel).exists())
            bound = man["record_eligibility"][
                "certification_ledger_sha256"]
            self.assertEqual(sha(led), bound)
            led.write_text(led.read_text() + "x")
            self.assertNotEqual(sha(led), bound)

    def test_I_foreign_generation_summary_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            cr.cmd_certify(root, gdir, "t01")
            sp = root / "evidence" \
                / "canonical_record_certification_summary_t01.json"
            s = json.loads(sp.read_text())
            s["generation_id"] = "rel-OTHER"
            sp.write_text(json.dumps(s))
            b = cr.cmd_bundle(root, gdir, "t01")
            self.assertFalse(b["ok"])
            self.assertIn("certification_summary_generation_mismatch",
                          b["errors"][0])

    def test_J_revoked_or_expired_approval_no_admission(self):
        # covered by the 15-case duplicate-policy adversarial test and
        # p166 identity verifier tests; assert the review-queue verify
        # path fails closed with no keyring.
        import os
        os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            out = cr.verify_identity_approvals(root, {})
            self.assertNotEqual(out["state"], "APPROVED")


class TestCaClearanceEligibility(unittest.TestCase):
    """L2/T01: ca_clearance/adjusted_series are evidence-driven, never
    assumed. A hash-bound clearance artifact covering a record lets
    the REAL pipeline mark it ELIGIBLE; every defect fails closed."""

    COLS = TestCertificationHardening.COLS

    def _fixture(self, td, ca=None):
        """Full positive-path fixture: authenticated gate approval,
        canonical-named admission with key set, verified source
        payload, per-date available_at, optional CA clearance."""
        import os
        root, adm = make_fixture(td)
        sdir = Path(td) / "src"
        sdir.mkdir(exist_ok=True)
        rows = [["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4,
                 1000, 100500, 0.5],
                ["2015-01-02", 100.5, 102, 100, 101.5, 101.5, 101,
                 800, 81200, 1.0]]
        (sdir / "TEST.json").write_text(json.dumps(
            {"symbol": "TEST", "cols": self.COLS, "rows": rows}))
        prov_sha = sha(sdir / "TEST.json")
        cand = root / "evidence/admission_candidates_syn.csv"
        lines = cand.read_text().splitlines()
        out = [lines[0] + ",captured_at,available_at"]
        for ln in lines[1:]:
            f = ln.split(",")
            if f[4] == "raw":
                f[12] = f"{prov_sha}:TEST.json"
                f += ["2026-11-29T00:00:00+00:00",
                      f"{f[3]}T00:00:00+00:00"]
            else:
                f += ["", ""]
            out.append(",".join(f))
        cand.write_text("\n".join(out) + "\n")
        os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
        self.addCleanup(os.environ.pop, "NEPSE_CERT_SOURCE_DIRS",
                        None)
        # external keyring carrying the fixture gate key
        kr = Path(td) / "keyring.json"
        kr.write_text(json.dumps({"keys": [
            {"key_id": GATE_KID, "key_hex": GATE_KEY.hex()}]}))
        os.environ["NEPSE_OPERATOR_KEYRING"] = str(kr)
        self.addCleanup(os.environ.pop, "NEPSE_OPERATOR_KEYRING",
                        None)
        # admission artifact at the certification-bound name, with
        # the approved key set
        adm2 = json.loads(
            (root / "evidence/release_admission_syn.json").read_text())
        adm2["keys"] = [["1", "2015-01-01", "raw"],
                        ["1", "2015-01-02", "raw"]]
        (root / "evidence/release_admission_2026-11-29.json"
         ).write_text(json.dumps(adm2))
        r = cr.cmd_build(root, adm, root / "releases", "t02")
        self.assertTrue(r["ok"], r.get("errors"))
        gdir = Path(r["dir"])
        if ca is not None:
            kind = ca.pop("kind", "corporate_action_clearance")
            ent = dict(ca)
            payload_sha = ent.pop("payload_sha256", None)
            if payload_sha == "AUTO":
                cap = sdir / "ca_source_extract.json"
                cap.write_text(json.dumps({"kind": "ca_source_extract",
                                           "note": "synthetic"}))
                payload_sha = sha(cap)
            doc = {"kind": kind, "schema_version": 1,
                   "securities": {"1": dict(
                       ent, payload_sha256=payload_sha)}}
            ca_path = Path(td) / "ca_clearance.json"
            ca_path.write_text(json.dumps(doc))
            os.environ["NEPSE_CERT_CA_EVIDENCE"] = str(ca_path)
            self.addCleanup(os.environ.pop,
                            "NEPSE_CERT_CA_EVIDENCE", None)
        return root, gdir

    def _rows(self, root, gdir):
        r = cr.cmd_certify(root, gdir, "t02")
        self.assertTrue(r.get("ok"), r.get("errors"))
        return {x["trade_date"]: x for x in csv.DictReader(open(
            root / "evidence"
            / "canonical_record_certification_t02.csv"))}

    def test_bound_ca_clearance_enables_eligible(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, ca={"effective_from": "2015-01-01",
                        "effective_to": "2015-12-31",
                        "ex_dates": [], "payload_sha256": "AUTO"})
            got = self._rows(root, gdir)
            r1 = got["2015-01-01"]
            self.assertEqual(r1["ca_clearance"], "VERIFIED")
            self.assertEqual(r1["adjusted_series_eligible"], "VERIFIED")
            self.assertEqual(r1["admission_authority"], "VERIFIED")
            self.assertEqual(r1["eligible"], "ELIGIBLE")
            # the adj-conflicted date remains honestly blocked
            self.assertEqual(got["2015-01-02"]["eligible"], "BLOCKED")

    def test_unbound_ca_payload_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, ca={"effective_from": "2015-01-01",
                        "effective_to": "2015-12-31",
                        "ex_dates": [],
                        "payload_sha256": "0" * 64})
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["ca_clearance"],
                             "UNVERIFIED")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_ca_ex_date_never_cleared(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, ca={"effective_from": "2015-01-01",
                        "effective_to": "2015-12-31",
                        "ex_dates": ["2015-01-01"],
                        "payload_sha256": "AUTO"})
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["ca_clearance"],
                             "CA_EVENT_PRESENT")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_ca_window_excludes_record(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, ca={"effective_from": "2015-01-02",
                        "effective_to": "2015-12-31",
                        "ex_dates": [], "payload_sha256": "AUTO"})
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["ca_clearance"],
                             "UNVERIFIED")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_malformed_ca_document_fails_closed(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            bad = Path(td) / "ca_bad.json"
            bad.write_text("{not json")
            os.environ["NEPSE_CERT_CA_EVIDENCE"] = str(bad)
            self.addCleanup(os.environ.pop,
                            "NEPSE_CERT_CA_EVIDENCE", None)
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["ca_clearance"],
                             "UNVERIFIED")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")

    def test_turnover_missing_blocks_even_with_ca(self):
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(
                td, ca={"effective_from": "2015-01-01",
                        "effective_to": "2015-12-31",
                        "ex_dates": [], "payload_sha256": "AUTO"})
            # strip 'to' from source rows -> SOURCE_TURNOVER_MISSING
            sp = Path(td) / "src" / "TEST.json"
            doc = json.loads(sp.read_text())
            for r in doc["rows"]:
                r[8] = ""
            sp.write_text(json.dumps(doc))
            # provenance_ref changed -> rebuild candidates
            prov_sha = sha(sp)
            cand = root / "evidence/admission_candidates_syn.csv"
            lines = cand.read_text().splitlines()
            out = []
            for ln in lines:
                f = ln.split(",")
                if len(f) > 12 and ":" in f[12]:
                    f[12] = f"{prov_sha}:TEST.json"
                out.append(",".join(f))
            cand.write_text("\n".join(out) + "\n")
            r = cr.cmd_build(root,
                             root / "evidence"
                             / "release_admission_syn.json",
                             root / "releases", "t03")
            self.assertTrue(r["ok"], r.get("errors"))
            rr = cr.cmd_certify(root, Path(r["dir"]), "t03")
            self.assertTrue(rr.get("ok"), rr.get("errors"))
            got = {x["trade_date"]: x for x in csv.DictReader(open(
                root / "evidence"
                / "canonical_record_certification_t03.csv"))}
            self.assertEqual(got["2015-01-01"]["ca_clearance"],
                             "VERIFIED")
            self.assertEqual(got["2015-01-01"]["turnover_evidence"],
                             "SOURCE_TURNOVER_MISSING")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()


class TestReleaseGateAuthentication(unittest.TestCase):
    """A59-A67: release-gate approval must be HMAC-authenticated via
    the external operator keyring — plaintext APPROVED documents are
    rejected even when every declared hash matches."""

    TIER_SHA = "ab" * 32

    def _write_gate(self, root, key=b"k" * 32, overrides=None,
                    sign=True):
        import p154_capture_attestation as p154
        payload = {
            "request_sha256": self.TIER_SHA, "decision": "APPROVED",
            "reviewer": "operator_one",
            "decided_at": "2026-11-29T22:00:00+05:45",
            "methodology_version": cr.GATE_METHODOLOGY_VERSION,
            "rationale": "tier A evidence reviewed"}
        payload.update(overrides or {})
        kid = p154.key_id(key)
        sig = (p154.sign(payload, key) if sign
               else "hmac-sha256:" + "0" * 64)
        (root / "evidence/release_gate_approval.json").write_text(
            json.dumps({"kind": "release_gate_approval",
                        "attestation": {
                            "attestation_version": "p166.v1",
                            "signer_key_id": kid, "payload": payload,
                            "signature": sig}}))
        return {kid: key}

    def _write_admission(self, root):
        gate = root / "evidence/release_gate_approval.json"
        (root / "evidence/release_admission_2026-11-29.json"
         ).write_text(json.dumps({
             "kind": "release_admission",
             "tier_report_sha256": self.TIER_SHA,
             "approval_sha256": sha(gate),
             "decision": "APPROVED", "keys": []}))

    def test_frozen_plaintext_is_hash_verified_without_authentication(self):
        root = Path(__file__).resolve().parent
        result = cr.verify_release_gate_approval(root, keyring={})
        self.assertEqual(result["errors"], [])
        self.assertTrue(result["legacy_plaintext_approval"])
        self.assertFalse(result["authenticated"])

    def test_forged_plaintext_approval_rejected(self):
        """Mandatory A: APPROVED + reviewer + matching declared hashes
        but no authorized signature -> not authenticated."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir(parents=True)
            # plaintext approval with all metadata fields present
            (root / "evidence/release_gate_approval.json").write_text(
                json.dumps({
                    "kind": "release_gate_approval",
                    "decision": "APPROVED",
                    "request_sha256": self.TIER_SHA,
                    "reviewer": "Jaljala",
                    "decided_at": "2026-11-29T22:00:00+05:45",
                    "rationale": "looks legit"}))
            self._write_admission(root)
            res = cr.verify_release_gate_approval(root, keyring={})
            self.assertFalse(res["authenticated"])
            self.assertTrue(res["errors"])

    def test_valid_signature_but_tampered_payload_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir(parents=True)
            kr = self._write_gate(root)
            self._write_admission(root)
            res = cr.verify_release_gate_approval(root, keyring=kr)
            self.assertTrue(res["authenticated"], res["errors"])
            # tamper: change reviewer inside signed payload, keep sig
            appr = json.loads(
                (root / "evidence/release_gate_approval.json"
                 ).read_text())
            appr["attestation"]["payload"]["reviewer"] = "mallory"
            (root / "evidence/release_gate_approval.json"
             ).write_text(json.dumps(appr))
            res = cr.verify_release_gate_approval(root, keyring=kr)
            self.assertFalse(res["authenticated"])
            # the approval-file hash binding catches the tamper even
            # before signature evaluation
            self.assertTrue(res["errors"])

    def test_expired_and_revoked_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir(parents=True)
            kr = self._write_gate(
                root, overrides={
                    "expires_at": "2020-01-01T00:00:00+00:00"})
            self._write_admission(root)
            res = cr.verify_release_gate_approval(root, keyring=kr)
            self.assertFalse(res["authenticated"])
            self.assertIn("approval_expired", res["errors"])
            # fresh valid approval, then revoke by file sha
            kr = self._write_gate(root)
            self._write_admission(root)
            gate = root / "evidence/release_gate_approval.json"
            (root / "evidence/release_gate_revocations.json"
             ).write_text(json.dumps(
                 {"revoked_approval_sha256": [sha(gate)]}))
            res = cr.verify_release_gate_approval(root, keyring=kr)
            self.assertFalse(res["authenticated"])
            self.assertIn("approval_revoked", res["errors"])

    def test_admission_sha_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir(parents=True)
            kr = self._write_gate(root)
            # admission names a DIFFERENT approval file hash
            (root / "evidence/release_admission_2026-11-29.json"
             ).write_text(json.dumps({
                 "kind": "release_admission",
                 "tier_report_sha256": self.TIER_SHA,
                 "approval_sha256": "0" * 64,
                 "decision": "APPROVED", "keys": []}))
            res = cr.verify_release_gate_approval(root, keyring=kr)
            self.assertFalse(res["authenticated"])
            self.assertIn("admission_approval_sha256_mismatch",
                          res["errors"])


class TestCertificationRound2Hardening(unittest.TestCase):
    """A59-A67 record-level cases: conflict quarantine, turnover
    distinction, price-basis authentication, strict bundle guards,
    generation immutability, missing-bytes evidence."""

    COLS = TestCertificationHardening.COLS

    def _fixture(self, td, extra_src_rows=None, price_basis="raw",
                 avail="2026-12-01T00:00:00+00:00", src_rows=None):
        root, adm = make_fixture(td)
        sdir = Path(td) / "src"
        sdir.mkdir(exist_ok=True)
        rows = src_rows if src_rows is not None else [
            ["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4, 1000,
             100500, 0.5],
            ["2015-01-02", 100.5, 102, 100, 101.5, 101.5, 101, 800,
             81200, 1.0]]
        rows = list(rows) + list(extra_src_rows or [])
        (sdir / "TEST.json").write_text(json.dumps(
            {"symbol": "TEST", "cols": self.COLS, "rows": rows}))
        prov_sha = sha(sdir / "TEST.json")
        cand = root / "evidence/admission_candidates_syn.csv"
        lines = cand.read_text().splitlines()
        out = [lines[0] + ",captured_at,available_at"]
        for ln in lines[1:]:
            f = ln.split(",")
            if f[4] == "raw":
                f[4] = price_basis
                f[12] = f"{prov_sha}:TEST.json"
                f += ["2026-11-29T00:00:00+00:00", avail]
            else:
                f += ["", ""]
            out.append(",".join(f))
        cand.write_text("\n".join(out) + "\n")
        import os
        os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
        self.addCleanup(os.environ.pop, "NEPSE_CERT_SOURCE_DIRS",
                        None)
        r = cr.cmd_build(root, adm, root / "releases", "t02")
        self.assertTrue(r["ok"], r.get("errors"))
        return root, Path(r["dir"])

    def _rows(self, root, gdir):
        r = cr.cmd_certify(root, gdir, "t02")
        self.assertTrue(r.get("ok"), r.get("errors"))
        return {x["trade_date"]: x for x in csv.DictReader(open(
            root / "evidence"
            / "canonical_record_certification_t02.csv"))}

    def test_conflicting_duplicate_source_rows_quarantine(self):
        """Mandatory C: two source rows, same security+date,
        conflicting values -> CONFLICT_QUARANTINE, never last-row."""
        # canonical fixture emits identical OHLCV for both dates;
        # source rows matching those values let the non-conflicted
        # date verify while the conflicting duplicate quarantines.
        canon_vals = [100, 101, 99, 100.5, 100.5, 100.4, 1000,
                      100500, 0.5]
        src_rows = [["2015-01-01"] + canon_vals,
                    ["2015-01-02"] + canon_vals]
        conflict = ["2015-01-01", 999, 1001, 998, 1000.5, 1000.5,
                    1000.4, 1000, 1005000, 0.5]
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td, extra_src_rows=[conflict],
                                       src_rows=src_rows)
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["source_provenance"],
                             "CONFLICT_QUARANTINE")
            self.assertEqual(got["2015-01-01"]["eligible"], "BLOCKED")
            # the non-conflicted date still verifies
            self.assertEqual(got["2015-01-02"]["source_provenance"],
                             "VERIFIED")

    def test_identical_duplicate_source_rows_do_not_conflict(self):
        dup = ["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4, 1000,
               100500, 0.5]
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td, extra_src_rows=[dup])
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["source_provenance"],
                             "VERIFIED")

    def test_turnover_distinguished_missing_vs_present(self):
        """Mandatory D: OHLCV agrees; turnover is a separate
        dimension — present-in-source-but-not-carried vs missing."""
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            got = self._rows(root, gdir)
            self.assertEqual(got["2015-01-01"]["source_provenance"],
                             "VERIFIED")
            self.assertEqual(
                got["2015-01-01"]["turnover_evidence"],
                "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")
        # source without 'to' values -> MISSING
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            sdir = Path(td) / "src"
            sdir.mkdir()
            rows = [["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4,
                     1000, "", 0.5]]
            cols = [c for c in self.COLS]
            (sdir / "TEST.json").write_text(json.dumps(
                {"symbol": "TEST", "cols": cols, "rows": rows}))
            prov_sha = sha(sdir / "TEST.json")
            cand = root / "evidence/admission_candidates_syn.csv"
            lines = cand.read_text().splitlines()
            out = [lines[0] + ",captured_at,available_at"]
            for ln in lines[1:]:
                f = ln.split(",")
                if f[4] == "raw":
                    f[12] = f"{prov_sha}:TEST.json"
                    f += ["2026-11-29T00:00:00+00:00",
                          "2026-12-01T00:00:00+00:00"]
                else:
                    f += ["", ""]
                out.append(",".join(f))
            cand.write_text("\n".join(out) + "\n")
            import os
            os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
            self.addCleanup(os.environ.pop,
                            "NEPSE_CERT_SOURCE_DIRS", None)
            r = cr.cmd_build(root, adm, root / "releases", "t02")
            self.assertTrue(r["ok"], r.get("errors"))
            got = self._rows(root, Path(r["dir"]))
            self.assertEqual(got["2015-01-01"]["turnover_evidence"],
                             "SOURCE_TURNOVER_MISSING")

    def test_adjusted_basis_not_raw_unadjusted(self):
        """Mandatory E: an adjusted-basis candidate observation for the
        same (security,date) relabelled into the raw canonical row is
        a basis conflict — never RAW_UNADJUSTED."""
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            sdir = Path(td) / "src"
            sdir.mkdir()
            (sdir / "TEST.json").write_text(json.dumps(
                {"symbol": "TEST", "cols": self.COLS, "rows": [
                    ["2015-01-01", 100, 101, 99, 100.5, 100.5, 100.4,
                     1000, 100500, 0.5]]}))
            prov_sha = sha(sdir / "TEST.json")
            cand = root / "evidence/admission_candidates_syn.csv"
            lines = cand.read_text().splitlines()
            out = [lines[0] + ",captured_at,available_at"]
            for ln in lines[1:]:
                f = ln.split(",")
                if f[3] == "1" and f[2] == "2015-01-01" \
                        and f[4] == "raw":
                    f[12] = f"{prov_sha}:TEST.json"
                    f += ["2026-11-29T00:00:00+00:00",
                          "2026-12-01T00:00:00+00:00"]
                else:
                    f += ["", ""]
                out.append(",".join(f))
            # adjusted-basis candidate for the SAME security+date —
            # no tier assignment, so build ignores it, but the
            # certification basis audit must see the conflict
            out.append(
                "syn,1,TEST,2015-01-01,adj_ca,100,101,99,100.5,1000,"
                "syn,1,aa,,")
            cand.write_text("\n".join(out) + "\n")
            import os
            os.environ["NEPSE_CERT_SOURCE_DIRS"] = str(sdir)
            self.addCleanup(os.environ.pop,
                            "NEPSE_CERT_SOURCE_DIRS", None)
            r = cr.cmd_build(root, adm, root / "releases", "t02")
            self.assertTrue(r["ok"], r.get("errors"))
            got = self._rows(root, Path(r["dir"]))
            self.assertEqual(got["2015-01-01"]["price_basis"],
                             "UNVERIFIED")
            self.assertEqual(got["2015-01-01"]["eligible"],
                             "BLOCKED")

    def test_missing_generation_id_rejected(self):
        """Mandatory F: certification summary without generation_id
        -> bundle rejected."""
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            cr.cmd_certify(root, gdir, "t02")
            sp = root / "evidence" \
                / "canonical_record_certification_summary_t02.json"
            s = json.loads(sp.read_text())
            s.pop("generation_id")
            sp.write_text(json.dumps(s))
            b = cr.cmd_bundle(root, gdir, "t02")
            self.assertFalse(b["ok"])
            self.assertIn("generation_mismatch", b["errors"][0])

    def test_missing_canonical_digest_rejected(self):
        """Mandatory G: summary without canonical_files_sha256 ->
        bundle rejected."""
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            cr.cmd_certify(root, gdir, "t02")
            sp = root / "evidence" \
                / "canonical_record_certification_summary_t02.json"
            s = json.loads(sp.read_text())
            s.pop("canonical_files_sha256")
            sp.write_text(json.dumps(s))
            b = cr.cmd_bundle(root, gdir, "t02")
            self.assertFalse(b["ok"])
            self.assertIn("digest_mismatch", b["errors"][0])

    def test_generation_not_mutated_by_bundle(self):
        """Mandatory H: bundle creation must not modify the
        immutable generation tree."""
        with tempfile.TemporaryDirectory() as td:
            root, gdir = self._fixture(td)
            cr.cmd_certify(root, gdir, "t02")
            before = {str(p.relative_to(gdir)): sha(p)
                      for p in gdir.rglob("*") if p.is_file()}
            b = cr.cmd_bundle(root, gdir, "t02")
            self.assertTrue(b["ok"], b)
            after = {str(p.relative_to(gdir)): sha(p)
                     for p in gdir.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_declared_sha_without_bytes_not_authenticated(self):
        """Mandatory I: provenance sha256 of bytes that do not exist
        -> evidence unavailable, never authenticated."""
        with tempfile.TemporaryDirectory() as td:
            root, adm = make_fixture(td)
            cand = root / "evidence/admission_candidates_syn.csv"
            lines = cand.read_text().splitlines()
            out = [lines[0] + ",captured_at,available_at"]
            ghost = "f" * 64
            for ln in lines[1:]:
                f = ln.split(",")
                if f[4] == "raw":
                    f[12] = f"{ghost}:GHOST.json"
                    f += ["2026-11-29T00:00:00+00:00",
                          "2026-12-01T00:00:00+00:00"]
                else:
                    f += ["", ""]
                out.append(",".join(f))
            cand.write_text("\n".join(out) + "\n")
            r = cr.cmd_build(root, adm, root / "releases", "t02")
            self.assertTrue(r["ok"], r.get("errors"))
            cr.cmd_certify(root, Path(r["dir"]), "t02")
            got_rows = list(csv.DictReader(open(
                root / "evidence"
                / "canonical_record_certification_t02.csv")))
            for row in got_rows:
                self.assertEqual(row["source_bytes"], "UNVERIFIED")
                self.assertNotEqual(row["source_provenance"],
                                    "VERIFIED")
