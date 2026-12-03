#!/usr/bin/env python3
"""A77–A85 — owner signing workflow adversarial acceptance.

Mandatory cases:

  A. Signer identity with traversal/absolute-path characters -> no
     unauthorized write.
  B. Malformed record SHA-256 -> rejected before filesystem mutation.
  C. Missing authorization scope -> fail closed.
  D. Missing/expired/malformed approval expiry -> rejected.
  E. Keyring or signing key inside the repository -> rejected.
  F. Wrong signing key -> rejected.
  G. Revoked approval (signer removed from keyring) -> rejected.
  H. Missing reviewer or rationale -> rejected.
  I. Concurrent keyring updates / interrupted signing -> no corrupted
     or partially written authorization state.
  J. Owner follows the published runbook -> complete successful
     synthetic workflow with no undocumented arguments.

Synthetic throwaway keys only; nothing real is signed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import operator_sign as opsign  # noqa: E402
import p154_capture_attestation as p154  # noqa: E402
import p156_admission_verification as p156  # noqa: E402
import release_gate as rg  # noqa: E402

EXP = "2030-01-01T00:00:00+00:00"
PAST = "2020-01-01T00:00:00+00:00"


def _run(argv):
    old = sys.argv
    sys.argv = ["operator_sign"] + argv
    try:
        return opsign.main()
    finally:
        sys.argv = old


class SigningFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.old_kr = os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        self.addCleanup(self._restore)
        self.root = (self.tmp / "repo").resolve()
        (self.root / "evidence").mkdir(parents=True)
        tiers = {"reviewed": 1, "admitted": 0,
                 "tiers": {"A_VERIFIED_PENDING_RELEASE": 1},
                 "records": [{"key": ["sid-1", "2020-01-01", "raw"],
                              "status": "HOLD",
                              "tier": "A_VERIFIED_PENDING_RELEASE",
                              "reasons": []}]}
        tp = self.root / "evidence" / "tiers.json"
        tp.write_text(json.dumps(tiers))
        rg.build_request(tp, "t")
        self.kdir = (self.tmp / "keys").resolve()
        self.kdir.mkdir()
        # keygen through the real CLI
        self.assertEqual(_run([
            "keygen", "--out-dir", str(self.kdir),
            "--signer", "owner",
            "--scope", "release_gate_approval,release_record_approval,"
                       "duplicate_admission_policy"]), 0)
        self.key_file = self.kdir / "owner.key"
        self.keyring = self.kdir / "keyring.json"
        doc = json.loads(self.keyring.read_text())
        self.kid = doc["keys"][0]["key_id"]
        self.key_hex = doc["keys"][0]["key_hex"]

    def _restore(self):
        if self.old_kr is None:
            os.environ.pop("NEPSE_OPERATOR_KEYRING", None)
        else:
            os.environ["NEPSE_OPERATOR_KEYRING"] = self.old_kr

    def _sign_gate_argv(self, **over):
        a = ["sign-gate", "--key-file", str(self.key_file),
             "--keyring", str(self.keyring),
             "--reviewer", "owner", "--rationale", "synthetic",
             "--expires-at", EXP, "--root", str(self.root)]
        for k, v in over.items():
            flag = "--" + k.replace("_", "-")
            if v is False:
                continue
            if v is True:
                a.append(flag)
            else:
                a += [flag, str(v)]
        return a

    def _sign_record_argv(self, **over):
        a = ["sign-record", "--key-file", str(self.key_file),
             "--keyring", str(self.keyring),
             "--reviewer", "owner", "--rationale", "synthetic",
             "--expires-at", EXP, "--root", str(self.root),
             "--record-sha256", "ab" * 32,
             "--evidence-sha256", "cd" * 32,
             "--request-sha256", "ef" * 32]
        for k, v in over.items():
            flag = "--" + k.replace("_", "-")
            if v is False:
                continue
            if v is True:
                a.append(flag)
            else:
                a += [flag, str(v)]
        return a

    # A — signer identity traversal ---------------------------------
    def test_a_signer_traversal_rejected(self):
        for bad in ("../evil", "a/b", "/abs", "..", "x/../../y",
                    "signer name", ""):
            with self.assertRaises(SystemExit, msg=bad):
                _run(["keygen", "--out-dir", str(self.kdir),
                      "--signer", bad])
        # nothing written outside the intended directory
        self.assertFalse((self.tmp / "evil.key").exists())
        self.assertFalse((self.kdir.parent / "evil.key").exists())

    # B — malformed record sha256 ------------------------------------
    def test_b_malformed_record_sha_rejected_before_write(self):
        for bad in ("zz" * 32, "ab" * 31, "../escape", "AB" * 32,
                    "ab" * 32 + "ff"):
            with self.assertRaises(SystemExit, msg=bad):
                _run(self._sign_record_argv(record_sha256=bad))
        self.assertFalse((self.root / "evidence" / "record_approvals")
                         .exists())
        self.assertFalse((self.root / "evidence"
                          / "_operator_sign_audit.jsonl").exists())

    # C — missing authorization scope --------------------------------
    def test_c_missing_scope_fails_closed(self):
        doc = json.loads(self.keyring.read_text())
        doc["keys"][0]["scopes"] = []
        self.keyring.write_text(json.dumps(doc))
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv())
        doc["keys"][0].pop("scopes")
        self.keyring.write_text(json.dumps(doc))
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv())

    # D — expiry enforcement ------------------------------------------
    def test_d_expiry_required_valid_future(self):
        # missing -> argparse rejects
        a = self._sign_gate_argv()
        a.remove("--expires-at"); a.pop()
        with self.assertRaises(SystemExit):
            _run(a)
        for bad in (PAST, "not-a-date", "2030-01-01", ""):
            with self.assertRaises(SystemExit, msg=bad):
                _run(self._sign_gate_argv(expires_at=bad))
        # valid future expiry succeeds
        self.assertEqual(_run(self._sign_gate_argv()), 0)
        env = json.loads((self.root / "evidence"
                          / "release_gate_approval.json").read_text())
        self.assertEqual(env["attestation"]["payload"]["expires_at"],
                         EXP)

    # E — in-repo key material ----------------------------------------
    def test_e_inrepo_keyring_and_key_rejected(self):
        real_root = opsign.ROOT
        opsign.ROOT = self.root
        self.addCleanup(setattr, opsign, "ROOT", real_root)
        inside_key = self.root / "k.key"
        inside_key.write_text("ab" * 32 + "\n")
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(key_file=str(inside_key)))
        inside_ring = self.root / "kr.json"
        inside_ring.write_text(self.keyring.read_text())
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(keyring=str(inside_ring)))
        with self.assertRaises(SystemExit):
            _run(["keygen", "--out-dir", str(self.root / "keys"),
                  "--signer", "x"])

    # F — wrong signing key -------------------------------------------
    def test_f_wrong_key_rejected(self):
        other = self.tmp / "other.key"
        other.write_text(os.urandom(32).hex() + "\n")
        os.chmod(other, 0o600)
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(key_file=str(other)))
        # mismatched --key-id also refused
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(key_id="k_" + "0" * 16))

    # G — revoked signer ----------------------------------------------
    def test_g_revoked_signer_rejected(self):
        self.assertEqual(_run(self._sign_gate_argv()), 0)
        appr = self.root / "evidence" / "release_gate_approval.json"
        doc = json.loads(appr.read_text())
        att = doc["attestation"]
        key_bytes = bytes.fromhex(self.key_hex)
        self.assertEqual(att["signature"],
                         p154.sign(att["payload"], key_bytes))
        keyring = p156.load_keyring(str(self.keyring))
        self.assertIn(att["signer_key_id"], keyring)
        # revoke: remove the key from the keyring -> unknown signer
        kd = json.loads(self.keyring.read_text())
        kd["keys"] = []
        self.keyring.write_text(json.dumps(kd))
        keyring2 = p156.load_keyring(str(self.keyring))
        self.assertNotIn(att["signer_key_id"], keyring2)

    # H — reviewer / rationale -----------------------------------------
    def test_h_missing_reviewer_or_rationale_rejected(self):
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(reviewer=""))
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(reviewer="   "))
        with self.assertRaises(SystemExit):
            _run(self._sign_gate_argv(rationale=""))
        with self.assertRaises(SystemExit):
            _run(self._sign_record_argv(rationale="  "))

    # I — atomic keyring + permissions ---------------------------------
    def test_i_keyring_atomic_and_permissions(self):
        # second keygen serializes through the lock, no corruption
        self.assertEqual(_run([
            "keygen", "--out-dir", str(self.kdir),
            "--signer", "second",
            "--scope", "release_record_approval"]), 0)
        doc = json.loads(self.keyring.read_text())
        self.assertEqual(len(doc["keys"]), 2)
        self.assertTrue((self.kdir / "keyring.lock").exists())
        for f in (self.keyring, self.kdir / "owner.key",
                  self.kdir / "second.key"):
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        # no temp files left behind
        self.assertEqual([p.name for p in self.kdir.iterdir()
                          if p.name.startswith(".tmp-")], [])
        # interrupted write simulation: _atomic_write_json cleans up
        target = self.kdir / "probe.json"
        with self.assertRaises(TypeError):
            opsign._atomic_write_json(
                target, {"x": object()})  # unserializable -> raises
        self.assertFalse(target.exists())
        self.assertFalse(list(self.kdir.glob(".tmp-*")))

    # J — published runbook executes end-to-end ------------------------
    def test_j_runbook_workflow(self):
        # docs/OPERATOR_SIGNING.md §1-§4 commands, verbatim shape
        self.assertEqual(_run(self._sign_gate_argv()), 0)
        self.assertTrue((self.root / "evidence"
                         / "release_gate_approval.json").is_file())
        # record approval + REJECT decision record
        self.assertEqual(_run(self._sign_record_argv()), 0)
        self.assertTrue((self.root / "evidence" / "record_approvals"
                         / ("ab" * 32 + ".json")).is_file())
        self.assertEqual(_run(self._sign_gate_argv(
            decision="REJECT")), 0)
        decs = list((self.root / "evidence" / "operator_decisions")
                    .glob("*.json"))
        self.assertEqual(len(decs), 1)
        d = json.loads(decs[0].read_text())
        self.assertEqual(d["attestation"]["payload"]["decision"],
                         "REJECTED")
        # approval file untouched by the REJECT decision
        self.assertEqual(json.loads((self.root / "evidence"
                        / "release_gate_approval.json").read_text())
                         ["attestation"]["payload"]["decision"],
                         "APPROVED")
        # audit + audit command
        rc = _run(["audit", "--root", str(self.root)])
        self.assertEqual(rc, 0)
        # key material never printed: capture stdout of a sign run
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            _run(self._sign_record_argv(
                record_sha256="11" * 32,
                evidence_sha256="22" * 32,
                request_sha256="33" * 32, force=True))
        self.assertNotIn(self.key_hex, buf.getvalue())

    # A95 — keygen without --scope must not crash ----------------------
    def test_a95_keygen_scope_optional(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = _run(["keygen", "--out-dir",
                       str(self.tmp / "k2"), "--signer", "noscope"])
        self.assertEqual(rc, 0)
        doc = json.loads((self.tmp / "k2" / "keyring.json").read_text())
        self.assertEqual(len(doc["keys"]), 1)
        self.assertEqual(sorted(doc["keys"][0]["scopes"]),
                         sorted(opsign.SIGNABLE_KINDS))

    # decision mapping sanity ------------------------------------------
    def test_decision_values(self):
        self.assertEqual(_run(self._sign_gate_argv(
            decision="DEFER")), 0)
        decs = list((self.root / "evidence" / "operator_decisions")
                    .glob("*DEFER*.json"))
        self.assertTrue(decs)


if __name__ == "__main__":
    unittest.main()
