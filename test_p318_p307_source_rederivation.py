"""Regression tests for the P318 P307 source-level re-derivation audit.

Verifies the committed re-derivation artifact is a PASS_PARTIAL with zero
violations, that G_FS/G_CHUL votes were actually re-derived (nonzero check
counts), and that the auditor fails closed on a tampered request vote.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import p318_p307_source_rederivation as rederiv

EVIDENCE = ROOT / "evidence"
REPORT = EVIDENCE / "p318_p307_source_rederivation_2026-12-21.json"


class TestCommittedArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())

    def test_verdict_partial_pass_zero_violations(self):
        self.assertEqual(self.report["verdict"], "PASS_PARTIAL")
        self.assertEqual(self.report["violation_count"], 0)
        self.assertEqual(self.report["violations"], [])
        self.assertEqual(self.report["admitted_records"], 0)

    def test_all_requests_covered(self):
        self.assertEqual(self.report["requests"], 1352)
        self.assertEqual(self.report["corrected_field_entries"], 7545)

    def test_fs_and_chukul_actually_rederived(self):
        st = self.report["stats"]
        self.assertGreater(st["G_FS"]["checked"], 0)
        self.assertEqual(st["G_FS"]["mismatch"], 0)
        self.assertEqual(st["G_FS"]["absent"], 0)
        self.assertGreater(st["G_CHUKUL"]["checked"], 0)
        self.assertEqual(st["G_CHUKUL"]["mismatch"], 0)
        self.assertEqual(st["G_CHUKUL"]["absent"], 0)

    def test_srijan_gap_disclosed(self):
        st = self.report["stats"]["G_SRIJAN"]
        self.assertGreater(st["votes"], 0)
        self.assertEqual(st["rederived"], 0)
        self.assertIn("staging", st["note"])

    def test_input_hash_present(self):
        self.assertIn("chukul_candidates_sha256",
                      self.report["input_hashes"])
        self.assertEqual(len(self.report["input_hashes"]
                             ["chukul_candidates_sha256"]), 64)


class TestFailsClosedOnTamper(unittest.TestCase):
    """Mutating a recorded G_FS vote must produce a violation and rc=1."""

    def test_mutated_fs_vote_detected(self):
        reqs = rederiv.load_requests()
        dates = {r["trade_date"] for r in reqs}
        recon = rederiv.load_recon(dates)
        chukul = rederiv.load_chukul()

        target = None
        for r in reqs:
            key = (r["trade_date"], r["symbol"])
            if key in recon and "G_FS" in r["evidence"].get(
                    "high", {}).get("all_votes", {}):
                target = r
                break
        self.assertIsNotNone(target)

        reqs_copy = [json.loads(json.dumps(target))]
        src_val = recon[(target["trade_date"], target["symbol"])]["high"]
        reqs_copy[0]["evidence"]["high"]["all_votes"]["G_FS"] = \
            (src_val + 1) if src_val is not None else 1
        self.assertNotEqual(
            rederiv.canon(reqs_copy[0]["evidence"]["high"]["all_votes"]
                          ["G_FS"]),
            rederiv.canon(src_val))

        tmp = Path(tempfile.mkdtemp()) / "report.json"
        with mock.patch.object(rederiv, "load_requests",
                               return_value=reqs_copy), \
             mock.patch.object(rederiv, "load_recon",
                               return_value=recon), \
             mock.patch.object(rederiv, "load_chukul",
                               return_value=chukul), \
             mock.patch.object(rederiv, "OUT", tmp):
            rc = rederiv.main()

        self.assertEqual(rc, 1)
        out = json.loads(tmp.read_text())
        self.assertEqual(out["verdict"], "FAIL")
        self.assertGreater(out["violation_count"], 0)
        self.assertEqual(out["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
