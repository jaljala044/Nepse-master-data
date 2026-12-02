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


def sha(p):
    return cr.sha256_file(Path(p))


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
    appr = {"kind": "release_gate_approval", "decision": "APPROVED",
            "request_sha256": sha(tp), "reviewer": "SYN",
            "decided_at": "2026-12-01T00:00:00+00:00",
            "rationale": "synthetic"}
    (troot / "evidence/release_gate_approval.json").write_text(
        json.dumps(appr))
    adm = {"schema_version": 1, "kind": "release_admission",
           "request": "release_gate_request_syn.json",
           "tier_report": "exception_admission_tiers_syn.json",
           "tier_report_sha256": sha(tp),
           "approval_sha256": sha(troot / "evidence"
                                  / "release_gate_approval.json"),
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
            p = root / "evidence/release_gate_approval.json"
            d = json.loads(p.read_text())
            d["decision"] = "REJECTED"
            p.write_text(json.dumps(d))
        r = self._build(m)
        self.assertFalse(r["ok"])

    def test_conflicting_approval_request_hash_blocks(self):
        def m(root):
            p = root / "evidence/release_gate_approval.json"
            d = json.loads(p.read_text())
            d["request_sha256"] = "0" * 64
            p.write_text(json.dumps(d))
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
            p = root / "evidence/release_gate_approval.json"
            d = json.loads(p.read_text())
            d["decided_at"] = "2026-12-01T00:00:00"  # no timezone
            p.write_text(json.dumps(d))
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
    def test_absent_requests_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            res = cr.verify_identity_approvals(root)
            self.assertEqual(res["state"], "BLOCKED_APPROVAL")

    def test_self_approval_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_fixture(td)
            (root / "evidence/p165_admission_requests.json").write_text(
                json.dumps({"requests": [{
                    "request_id": "r1",
                    "record_key": {"field": "listing_on_nepse",
                                   "security_id": "1",
                                   "symbol": "TEST"}}]}))
            adir = root / "evidence/identity_record_approvals"
            adir.mkdir(parents=True)
            (adir / "r1.json").write_text(json.dumps({
                "kind": "identity_record_approval",
                "decision": "APPROVED", "request_id": "r1",
                "record_key": {"field": "x"},
                "proposed_value_sha256": "a" * 64,
                "original_value_sha256": "b" * 64,
                "methodology_version": "p165.v1",
                "effective_dates": {}, "restrictions": [],
                "source_hashes": {},
                "reviewer": "agent3", "submitted_by": "agent3",
                "decided_at": "2026-12-01T00:00:00+00:00",
                "rationale": "self"}))
            res = cr.verify_identity_approvals(root)
            self.assertEqual(res["state"], "BLOCKED_APPROVAL")
            self.assertTrue(any("unauthorized_reviewer" in e
                                for e in res["errors"]))


if __name__ == "__main__":
    unittest.main()
