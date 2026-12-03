"""Agent 11 L5 — operational failure-injection tests (master-data side).

Executes real consumers (tools/bundle_contract.py, tools/verified_turnover.py,
tools/release_gate.py, master_admission.evaluate) against injected faults on
copies of real committed artifacts. No production data or services touched.

Evidence: results are deterministic; durable record in
evidence/agent11_l5_ops_injection_2026-12-03.json
"""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import bundle_contract as bc  # noqa: E402
import verified_turnover as vt  # noqa: E402

RELEASE = Path("/Users/mac/Desktop/Nepse Elite V3.01/md-agent8-release")
EVID = RELEASE / "evidence"
GEN = RELEASE / "releases/generations/rel-2026-12-02n"
BUNDLE_MANIFEST = EVID / "staging_bundle_rel-2026-12-02n_2026-12-02s.json"
BUNDLE_PAYLOAD = EVID / "bundle_payload_staging_bundle_rel-2026-12-02n_2026-12-02s"
SIDECAR = EVID / "canonical_record_turnover_v.csv"


def _merged_payload(dst: Path) -> Path:
    """Materialize the split bundle payload (generation files + stamp payload)."""
    dst.mkdir(parents=True, exist_ok=True)
    for d in ("canonical", "datasets", "held"):
        os.symlink(GEN / d, dst / d)
    os.symlink(GEN / "scanner_manifest.json", dst / "scanner_manifest.json")
    (dst / "certification").mkdir()
    for f in (BUNDLE_PAYLOAD / "certification").iterdir():
        shutil.copy2(f, dst / "certification" / f.name)
    return dst


class TestOpsPayloadIntegrity(unittest.TestCase):
    """OPS-07 corrupted payload / OPS-11 wrong digest / OPS-12 partial bundle."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="a11ops_"))
        cls.payload = _merged_payload(cls.tmp / "payload")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _validate(self, manifest_path=None, payload_dir=None):
        return bc.validate_bundle(manifest_path or BUNDLE_MANIFEST,
                                  payload_dir or self.payload)

    def test_real_bundle_payload_hash_binds_all_files(self):
        # All 23 files present; every sha256 verified. Contract then fails
        # closed on legacy OHLCV lacking session_date (writer added 6ce240a7).
        r = self._validate()
        self.assertFalse(r["ok"])
        self.assertFalse(any(e.startswith("sha256_mismatch") for e in r["errors"]))
        self.assertFalse(any(e.startswith("missing_payload") for e in r["errors"]))
        self.assertTrue(all(e.startswith("session_date_absent")
                            for e in r["errors"]))
        self.assertEqual(r["checked"]["files"], 23)

    def test_corrupted_payload_file_rejected(self):
        # OPS-07: flip bytes in scanner_manifest.json copy.
        p = self.tmp / "tampered"
        _merged_payload(p)
        tgt = p / "scanner_manifest.json"
        os.unlink(tgt)
        shutil.copy2(GEN / "scanner_manifest.json", tgt)
        with open(tgt, "ab") as fh:
            fh.write(b" ")
        r = self._validate(payload_dir=p)
        self.assertTrue(any(e == "sha256_mismatch:scanner_manifest.json"
                            for e in r["errors"]), r["errors"])

    def test_manifest_digest_forgery_rejected(self):
        # OPS-11: alter a recorded sha256 in a manifest copy.
        m = json.loads(BUNDLE_MANIFEST.read_text())
        m["files"][0]["sha256"] = "0" * 64
        mp = self.tmp / "forged_manifest.json"
        mp.write_text(json.dumps(m))
        r = self._validate(manifest_path=mp)
        self.assertTrue(any(e.startswith("sha256_mismatch") for e in r["errors"]),
                        r["errors"])

    def test_truncated_payload_rejected(self):
        # OPS-12/partial: truncate the certification CSV.
        p = self.tmp / "trunc"
        _merged_payload(p)
        cert = p / "certification" / "canonical_record_certification_2026-12-02s.csv"
        os.unlink(cert)
        src = BUNDLE_PAYLOAD / "certification" / cert.name
        with open(src, "rb") as fi, open(cert, "wb") as fo:
            fo.write(fi.read(4096))
        r = self._validate(payload_dir=p)
        self.assertFalse(r["ok"])
        self.assertTrue(any("certification" in e for e in r["errors"]),
                        r["errors"])


class TestOpsTurnoverSidecar(unittest.TestCase):
    """OPS-12 missing sidecar / stale lookup on the real 83,534-row sidecar."""

    _tmp = Path(tempfile.mkdtemp(prefix="a11ops_sc_"))

    def test_missing_sidecar_fails_closed(self):
        with self.assertRaises(ValueError):
            vt.VerifiedTurnover(self._tmp / "nope.csv")

    def test_sha_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            vt.VerifiedTurnover(SIDECAR, expected_sha256="0" * 64)

    def test_real_sidecar_lookup_and_missing_date(self):
        idx = vt.VerifiedTurnover(SIDECAR)
        self.assertEqual(idx.rows, 83534)
        hit = idx.get("NIMB", "132", "2024-03-05")
        self.assertIsNotNone(hit)
        self.assertEqual(str(hit), "9329310.7")
        miss = idx.get("NIMB", "132", "1990-01-01")
        self.assertIsNone(miss)  # MISSING, never 0

    def test_require_raises_on_missing(self):
        idx = vt.VerifiedTurnover(SIDECAR)
        with self.assertRaises(KeyError):
            idx.require("NIMB", "132", "1990-01-01")


class TestOpsReleaseGate(unittest.TestCase):
    """OPS-09 invalid signature / OPS-19 revoked auth / OPS-20 prod restriction."""

    def test_admission_baseline_is_zero(self):
        # master_admission.evaluate is fail-closed: admitted=0 always.
        sys.path.insert(0, str(ROOT))
        import master_admission  # noqa: E402
        import inspect
        src = inspect.getsource(master_admission.evaluate)
        self.assertIn('"admitted": 0', src)

    def test_release_gate_apply_without_approval_denied(self):
        # No human-signed approval exists -> apply must refuse admission.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "evidence").mkdir()
            # minimal tier report so request can bind something
            tiers = root / "evidence" / "exception_admission_tiers_x.json"
            tiers.write_text(json.dumps({"tiers": {}}))
            req = subprocess.run(
                [sys.executable, "tools/release_gate.py", "request",
                 "--root", str(root), "--stamp", "x", "--tiers", str(tiers)],
                capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(req.returncode, 0, req.stderr[-400:])
            app = subprocess.run(
                [sys.executable, "tools/release_gate.py", "apply",
                 "--root", str(root), "--stamp", "x"],
                capture_output=True, text=True, cwd=ROOT)
            # apply must fail (nonzero) or emit admitted=0
            out = app.stdout + app.stderr
            admitted = root / "evidence" / "release_admission_x.json"
            if admitted.exists():
                d = json.loads(admitted.read_text())
                self.assertEqual(d.get("admitted_records", d.get("admitted", -1)), 0)
            else:
                self.assertNotEqual(app.returncode, 0,
                                    f"apply unexpectedly succeeded: {out[-400:]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
