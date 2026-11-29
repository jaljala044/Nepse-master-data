"""Integrity checks for the P115 security-master / admission-evidence build."""
import csv
import hashlib
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"


def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


class SecurityMasterAdmissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = rows(ROOT / f"evidence/security_identity_lifecycle_master_{STAMP}.csv")
        cls.candidates = rows(ROOT / f"evidence/admission_candidates_{STAMP}.csv")
        cls.sources = json.loads((ROOT / f"evidence/exception_admission_sources_{STAMP}.json").read_text())
        cls.tiers = json.loads((ROOT / f"evidence/exception_admission_tiers_{STAMP}.json").read_text())

    def test_master_covers_full_equity_universe(self):
        self.assertEqual(len(self.master), 281)
        self.assertEqual(len({r["symbol"] for r in self.master}), 281)
        self.assertEqual(len({r["security_id"] for r in self.master}), 281)

    def test_sources_do_not_self_reference_candidates(self):
        cand_path = f"evidence/admission_candidates_{STAMP}.csv"
        for sid, entry in self.sources.items():
            self.assertNotEqual(entry["local_path"], cand_path, sid)
            data = (ROOT / entry["local_path"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"], sid)
            self.assertEqual(len(entry["commit"]), 40)
            self.assertTrue(entry["repository"])
            self.assertTrue(entry["source_path"])

    def test_source_records_index_their_own_extract(self):
        extract_rows = {}
        for sid, entry in self.sources.items():
            extract_rows[sid] = len(rows(ROOT / entry["local_path"]))
        for r in self.candidates:
            n = int(r["source_record"])
            self.assertGreaterEqual(n, 1)
            self.assertLessEqual(n, extract_rows[r["source_id"]], r["source_id"])

    def test_candidate_sets_match_extracts(self):
        counts = {}
        for sid, entry in self.sources.items():
            counts[sid] = len(rows(ROOT / entry["local_path"]))
        by_set = {}
        for r in self.candidates:
            by_set[r["source_id"]] = by_set.get(r["source_id"], 0) + 1
        self.assertEqual(by_set, counts)
        self.assertEqual(len(self.candidates), sum(counts.values()))

    def test_admission_remains_zero_hold(self):
        report = self.tiers["report"]
        self.assertEqual(report["admitted"], 0)
        self.assertEqual(report["reviewed"], len(self.candidates))
        for rec in report["records"]:
            self.assertEqual(rec["status"], "HOLD")
        self.assertIn("D_QUARANTINED", report["tiers"])


if __name__ == "__main__":
    unittest.main()
