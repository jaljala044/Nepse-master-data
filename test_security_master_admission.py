"""Integrity checks for the P115 security-master / admission-evidence build."""
import csv
import glob
import hashlib
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = "2026-11-29"
TIERS = {"A_VERIFIED_PENDING_RELEASE", "B_CROSS_SOURCE_VALIDATED_RESEARCH",
         "C_PARTIALLY_VERIFIED_DEVELOPMENT", "D_QUARANTINED"}


def rows(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


class SecurityMasterAdmissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = rows(ROOT / f"evidence/security_identity_lifecycle_master_{STAMP}.csv")
        cls.cand_paths = sorted(glob.glob(str(ROOT / f"evidence/admission_candidates_*_{STAMP}.csv")))
        cls.candidates = []
        for p in cls.cand_paths:
            cls.candidates.extend(rows(Path(p)))
        cls.assign_paths = sorted(glob.glob(str(ROOT / f"evidence/admission_tier_assignments_*_{STAMP}.csv")))
        cls.assignments = []
        for p in cls.assign_paths:
            cls.assignments.extend(rows(Path(p)))
        cls.sources = json.loads((ROOT / f"evidence/exception_admission_sources_{STAMP}.json").read_text())
        cls.tiers = json.loads((ROOT / f"evidence/exception_admission_tiers_{STAMP}.json").read_text())

    def test_master_covers_full_equity_universe(self):
        self.assertEqual(len(self.master), 281)
        self.assertEqual(len({r["symbol"] for r in self.master}), 281)
        self.assertEqual(len({r["security_id"] for r in self.master}), 281)

    def test_sources_do_not_self_reference_candidates(self):
        cand_paths = {Path(p).relative_to(ROOT).as_posix() for p in self.cand_paths}
        for sid, entry in self.sources.items():
            self.assertNotIn(entry["local_path"], cand_paths, sid)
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
        # Archive rows superseded by the official feed on shared business
        # keys are counted but not re-classified.
        superseded = self.tiers.get("official_superseded_archive_rows", 0)
        self.assertEqual(report["reviewed"], len(self.candidates) - superseded)
        self.assertIn("D_QUARANTINED", report["tiers"])
        # Per-record detail lives in the assignment CSVs; every row must be
        # HOLD-classified (no admitted tier exists) and counts must match.
        self.assertEqual(len(self.assignments), report["reviewed"])
        tier_counts = {}
        for r in self.assignments:
            self.assertIn(r["tier"], TIERS)
            tier_counts[r["tier"]] = tier_counts.get(r["tier"], 0) + 1
        self.assertEqual(tier_counts, report["tiers"])

    def test_only_ledger_keys_may_duplicate_across_sources(self):
        # The official feed supersedes archive rows on shared keys, so the
        # only remaining cross-source duplicates must involve the
        # exception ledger (dispute records kept on purpose).
        by_key = {}
        for r in self.assignments:
            by_key.setdefault((r["security_id"], r["trade_date"],
                               r["price_basis"]), []).append(r["candidate_set"])
        for key, sets in by_key.items():
            if len(sets) > 1:
                self.assertIn("exception_ledger", sets, key)


if __name__ == "__main__":
    unittest.main()
