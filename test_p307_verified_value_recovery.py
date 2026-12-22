"""P307 regression tests: verified replacement OHLCV recovery (issue #28)."""
import csv
import json
import unittest
import tempfile
import hashlib
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
STAMP = "2026-12-01"
ADJ = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
SUMMARY = EV / f"p307_verified_value_recovery_{STAMP}.json"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]


def batch_csvs():
    return sorted(EV.glob(f"p307_corrected_records_batch_*_{STAMP}.csv"))


def batch_jsons():
    return sorted(EV.glob(f"p307_admission_requests_batch_*_{STAMP}.json"))


class TestP307VerifiedValueRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = batch_csvs()
        cls.rows = []
        for f in cls.files:
            with open(f, newline="") as fh:
                cls.rows.extend(csv.DictReader(fh))
        cls.summary = json.loads(SUMMARY.read_text())
        with open(ADJ, newline="") as f:
            cls.adj = list(csv.DictReader(f))

    def test_all_1352_gaps_covered_once_per_field(self):
        self.assertEqual(len(self.adj), 1352)
        per_gap = {}
        for r in self.rows:
            per_gap.setdefault(r["gap_id"], set()).add(r["field"])
        self.assertEqual(len(per_gap), 1352)
        for gid, fs in per_gap.items():
            self.assertEqual(fs, set(FIELDS), gid)
        self.assertEqual(len(self.rows), 1352 * 7)

    def test_batches_partition_records(self):
        # 15 batches: batch_00 = 14 consensus candidates, rest = 100/batch
        sizes = []
        for f in self.files:
            with open(f, newline="") as fh:
                sizes.append(len({r["gap_id"] for r in csv.DictReader(fh)}))
        self.assertEqual(sizes[0], 14)
        self.assertEqual(sum(sizes[1:]), 1338)
        self.assertTrue(all(s == 100 for s in sizes[1:-1]))
        self.assertEqual(sizes[-1], 38)

    def test_batch00_is_the_14_consensus_candidates(self):
        target = {r["gap_id"] for r in self.adj
                  if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"}
        self.assertEqual(len(target), 14)
        with open(self.files[0], newline="") as f:
            got = {r["gap_id"] for r in csv.DictReader(f)}
        self.assertEqual(got, target)

    def test_corrected_requires_two_independent_groups(self):
        for r in self.rows:
            if r["status"] == "CORRECTED":
                groups = r["supporting_groups"].split("|")
                self.assertGreaterEqual(len(groups), 2, r)
                self.assertNotIn("G_FS", groups
                                 if r["field"] in ("open", "close") else [])
                self.assertTrue(r["corrected_value"])
            else:
                self.assertEqual(r["corrected_value"], "")

    def test_floorsheet_never_votes_open_close(self):
        for r in self.rows:
            if r["field"] in ("open", "close") and r["status"] == "CORRECTED":
                self.assertNotIn("G_FS", r["supporting_groups"])

    def test_txn_count_never_corrected(self):
        for r in self.rows:
            if r["field"] == "txn_count":
                self.assertNotEqual(r["status"], "CORRECTED")

    def test_dissent_recorded_not_hidden(self):
        # KMCDB volume: floorsheet dissents from published consensus
        k = [r for r in self.rows
             if r["gap_id"] == "P266-OHV-2015-08-06-KMCDB"
             and r["field"] == "volume"][0]
        self.assertEqual(k["status"], "CORRECTED")
        self.assertEqual(k["corrected_value"], "4194")
        self.assertIn("G_FS", k["dissenting"])

    def test_admission_requests_fail_closed(self):
        reqs = 0
        for f in batch_jsons():
            d = json.loads(f.read_text())
            self.assertEqual(d["admitted_records"], 0)
            reqs += d["correction_requests"]
            for q in d["requests"]:
                self.assertEqual(q["requested_action"],
                                 "ADMIT_CORRECTED_FIELD_VALUES")
                self.assertTrue(q["corrected_fields"])
                self.assertIn("independent_reviewer",
                              q["requires"])
                self.assertEqual(q["admitted_records"], 0)
        self.assertEqual(reqs, 1352)

    def test_summary_lineage_and_counts(self):
        self.assertEqual(self.summary["gap_records"], 1352)
        self.assertEqual(self.summary["admitted_records"] if "admitted_records" in self.summary else 0, 0)
        # ibliss proven identical to srijan-lineage -> folded, not independent
        lc = self.summary["lineage_check"]
        self.assertGreaterEqual(lc["srijan"]["identical_records"],
                                lc["srijan"]["compared"] - 2)
        self.assertLess(lc["chukul"]["identical_records"],
                        lc["chukul"]["compared"])
        corr = sum(b["records_with_corrections"] for b in self.summary["batches"])
        self.assertEqual(corr, 1352)

    def test_no_correction_without_support(self):
        # every CORRECTED field must have non-empty supporting_groups
        bad = [r for r in self.rows if r["status"] == "CORRECTED"
               and not r["supporting_groups"]]
        self.assertEqual(bad, [])




class TestSourceLineageHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import p307_verified_value_recovery as module
        cls.module = module

    def test_identical_duplicate_rows_are_counted_and_not_overwritten(self):
        m = self.module
        m.SOURCE_DUPLICATE_COUNTS.clear()
        values = m.UniqueSourceMap("TEST_SOURCE")
        values[("2015-01-01", "TEST")] = {"close": 10}
        values[("2015-01-01", "TEST")] = {"close": 10}
        self.assertEqual(values[("2015-01-01", "TEST")], {"close": 10})
        self.assertEqual(m.SOURCE_DUPLICATE_COUNTS["TEST_SOURCE:identical_duplicate_rows"], 1)

    def test_conflicting_duplicate_rows_fail_closed(self):
        m = self.module
        m.SOURCE_DUPLICATE_COUNTS.clear()
        values = m.UniqueSourceMap("TEST_SOURCE")
        values[("2015-01-01", "TEST")] = {"close": 10}
        with self.assertRaisesRegex(ValueError, "conflicting duplicate source key"):
            values[("2015-01-01", "TEST")] = {"close": 11}
        self.assertEqual(m.SOURCE_DUPLICATE_COUNTS["TEST_SOURCE:conflicting_duplicate_keys"], 1)

    def test_source_manifest_hash_is_stable_and_order_independent(self):
        m = self.module
        a = {"b.csv": "b" * 64, "a.csv": "a" * 64}
        b = {"a.csv": "a" * 64, "b.csv": "b" * 64}
        self.assertEqual(m.build_source_manifest(a), m.build_source_manifest(b))
        self.assertEqual(len(m.build_source_manifest(a)), 64)

    def test_ibliss_fold_requires_complete_high_identity(self):
        m = self.module
        good = {
            "srijan": {"compared": 100, "identical_records": 100, "uncomparable_records": 0},
            "zeuton": {"compared": 100, "identical_records": 100, "uncomparable_records": 0},
        }
        self.assertTrue(m.ibliss_lineage_verified(good))
        low_match = dict(good, srijan={"compared": 100, "identical_records": 99, "uncomparable_records": 0})
        self.assertFalse(m.ibliss_lineage_verified(low_match))
        incomplete = dict(good, srijan={"compared": 100, "identical_records": 100, "uncomparable_records": 1})
        self.assertFalse(m.ibliss_lineage_verified(incomplete))
        no_overlap = {"srijan": {"compared": 0, "identical_records": 0, "uncomparable_records": 0}}
        self.assertFalse(m.ibliss_lineage_verified(no_overlap))
        # Large complete overlap must still be rejected when an incomplete overlap
        # exists, even if the complete proportion otherwise passes the threshold.
        large_match = {
            "srijan": {"compared": 1000, "identical_records": 1000, "uncomparable_records": 1},
            "zeuton": {"compared": 1000, "identical_records": 1000, "uncomparable_records": 0},
        }
        self.assertFalse(m.ibliss_lineage_verified(large_match))


    def test_snapshot_matches_hash_and_rejects_changed_source(self):
        m = self.module
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "test.csv"
            raw = b"symbol,close\nTEST,12\n"
            p.write_bytes(raw)
            with patch.object(m, "ROOT", root), patch.object(m, "STG", root / "staging"), patch.object(m, "SOURCE_FILE_HASHES", {}), patch.object(m, "SOURCE_MISSING", set()):
                with m.source_csv(p) as stream:
                    p.write_bytes(b"symbol,close\nTEST,99\n")
                    self.assertEqual(list(csv.DictReader(stream))[0]["close"], "12")
                self.assertEqual(m.SOURCE_FILE_HASHES["repository:test.csv"], hashlib.sha256(raw).hexdigest())
                with self.assertRaisesRegex(ValueError, "source changed"):
                    m.source_csv(p)

    def test_missing_manifest_and_namespace_separation(self):
        m = self.module
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stg = root / "staging"
            stg.mkdir()
            with patch.object(m, "ROOT", root), patch.object(m, "STG", stg), patch.object(m, "SOURCE_FILE_HASHES", {}), patch.object(m, "SOURCE_MISSING", set()):
                missing = stg / "same.csv"
                m.record_missing(missing)
                self.assertEqual(m.SOURCE_MISSING, {"staging:same.csv"})
                (root / "same.csv").write_text("symbol\nTEST\n")
                with m.source_csv(root / "same.csv"):
                    pass
                self.assertIn("repository:same.csv", m.SOURCE_FILE_HASHES)
                manifest = {**m.SOURCE_FILE_HASHES, **{k: None for k in m.SOURCE_MISSING}}
                self.assertNotEqual(m.build_source_manifest(manifest), m.build_source_manifest(m.SOURCE_FILE_HASHES))
                missing.write_text("symbol\nTEST\n")
                with self.assertRaisesRegex(ValueError, "source changed"):
                    m.source_csv(missing)

    def test_nonfinite_and_invalid_numbers(self):
        m = self.module
        for value in ("NaN", "inf", "-Infinity", "1e999", "garbage", "", None):
            with self.subTest(value=value):
                self.assertIsNone(m.num(value))
        self.assertEqual(m.num("0"), 0)
        self.assertEqual(m.num("1,234.50"), 1234.5)
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            m.canon(float("nan"))

    def test_duplicate_gap_ids_and_immutable_output(self):
        m = self.module
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stg = root / "data/staging"
            stg.mkdir(parents=True)
            adj = root / "adj.csv"
            adj.write_text("gap_id,trade_date,symbol\nG,2015-01-01,ABC\nG,2015-01-02,ABC\n")
            existing = root / "existing"
            existing.mkdir()
            sentinel = existing / "evidence.json"
            sentinel.write_text("original")
            with patch.object(m, "ROOT", root), patch.object(m, "ARC", root), patch.object(m, "STG", stg), patch.object(m, "ADJ", adj), patch.object(m, "SOURCE_FILE_HASHES", {}), patch.object(m, "SOURCE_MISSING", set()):
                with self.assertRaises(FileExistsError):
                    m.main(["--archive-root", str(root), "--output-dir", str(existing)])
                self.assertEqual(sentinel.read_text(), "original")
                output = root / "new"
                with self.assertRaisesRegex(ValueError, "duplicate gap IDs"):
                    m.main(["--archive-root", str(root), "--output-dir", str(output)])
                self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
