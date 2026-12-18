"""P307 regression tests: verified replacement OHLCV recovery (issue #28)."""
import csv
import json
import unittest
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


if __name__ == "__main__":
    unittest.main()
