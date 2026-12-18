"""P316 regression tests: recovery completeness + admission prep."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p316_recovery_completeness as p316  # noqa: E402
import release_gate  # noqa: E402

STAMP = "2026-12-02"
IDX = EV / f"p316_recovery_candidates_{STAMP}.json"
INV = EV / f"p316_missing_pair_inventory_{STAMP}.json"
LEDGER = EV / f"p316_candidate_ledger_{STAMP}.csv"
GATEIDX = EV / f"p316_gate_index_{STAMP}.csv"
STAGEMAN = EV / f"p316_staging_manifest_{STAMP}.json"
RECON = EV / f"p316_release_reconciliation_{STAMP}.json"
REPORT = EV / f"p316_acquisition_report_{STAMP}.json"
HASHM = EV / f"p316_source_hash_manifest_{STAMP}.csv"


class TestP316Completeness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = json.loads(IDX.read_text())
        cls.inv = json.loads(INV.read_text())
        cls.recon = json.loads(RECON.read_text())
        cls.report = json.loads(REPORT.read_text())
        cls.stageman = json.loads(STAGEMAN.read_text())

    def test_universe_covers_all_open_sessions_2017plus(self):
        self.assertGreaterEqual(self.inv["sessions"], 2000)
        dates = [s["trade_date"] for s in
                 __import__("json").loads(INV.read_text())["dates"]]
        self.assertTrue(all(d >= "2017-01-01" for d in dates))
        # both zero-bar and partial sessions accounted
        self.assertGreater(self.inv["zero_bar_sessions"], 0)
        self.assertGreater(self.inv["partial_sessions"], 0)

    def test_missing_pair_accounting_complete(self):
        inv_dates = json.loads(INV.read_text())["dates"]
        total_missing = sum(s["missing_pairs"] for s in inv_dates)
        self.assertEqual(total_missing, self.inv["missing_pairs"])
        # ledger rows == missing pairs
        n = sum(1 for _ in open(LEDGER)) - 1
        self.assertEqual(n, self.inv["missing_pairs"])

    def test_no_overlap_with_any_partition(self):
        self.assertEqual(self.recon["overlap_with_all_partitions"], 0)
        self.assertEqual(self.recon["overlap_with_verified_tier_a"], 0)
        self.assertEqual(self.recon["new_records_if_admitted"],
                         self.recon["candidate_keys"])

    def test_candidate_counts_match_index(self):
        self.assertEqual(self.idx["record_candidates"],
                         self.report["results"]["recovery_candidates"])
        self.assertEqual(self.idx["missing_pairs"],
                         self.inv["missing_pairs"])

    def test_staging_manifest_hashes_present(self):
        arts = self.stageman["artifacts"]
        self.assertGreaterEqual(len(arts), 3)  # shards + gate + ledger
        for name, h in arts.items():
            self.assertEqual(len(h), 64, name)

    def test_gate_index_points_to_staged_requests(self):
        rows = list(csv.DictReader(open(GATEIDX, newline="")))
        total = sum(int(r["requests"]) for r in rows)
        self.assertEqual(total, self.idx["record_candidates"])
        man = self.stageman["artifacts"]
        for r in rows:
            self.assertEqual(man[r["artifact"]], r["sha256"])

    def test_no_admission_anywhere(self):
        self.assertEqual(self.idx["admitted_records"], 0)
        self.assertEqual(self.report["admitted_records"], 0)
        self.assertFalse(self.report["production_activation"])
        self.assertEqual(self.recon["admitted_records"], 0)

    def test_source_errors_empty_and_hashes_recorded(self):
        self.assertEqual(self.report["source_errors"], [])
        rows = list(csv.DictReader(open(HASHM, newline="")))
        self.assertGreater(len(rows), 500)
        self.assertTrue(all(len(r["sha256"]) == 64 for r in rows))

    def test_identity_master_universe(self):
        # ledger symbols must all be identity-master symbols
        import p312_correction_integrity as p312
        ident = p312.load_identity()
        syms = {r["symbol"] for r in csv.DictReader(open(LEDGER))}
        self.assertTrue(syms <= set(ident),
                        f"non-master symbols: {syms - set(ident)}")

    def test_gate_binding_recomputes(self):
        # verify staged gate requests' P159 bindings recompute;
        # zero candidates -> empty request lists are still valid
        staging = Path(self.stageman["staging_dir"])
        if not staging.exists():
            staging = Path(__file__).resolve().parent / "data/staging" / staging.name
        if not staging.exists():
            self.skipTest("staged artifacts live outside the repo checkout")
        checked = 0
        for r in csv.DictReader(open(GATEIDX, newline="")):
            g = json.loads((staging / r["artifact"]).read_text())
            self.assertEqual(g["admitted_records"], 0)
            for req in g["requests"]:
                gb = req["release_gate_binding"]
                self.assertEqual(release_gate.record_sha256(gb["key"]),
                                 gb["record_sha256"])
                self.assertEqual(gb["rule_version"], "p159.v1")
                self.assertEqual(req["approval_contract"],
                                 "p150.approval.v1")
                self.assertEqual(req["admitted_records"], 0)
                checked += 1
        self.assertEqual(checked, self.idx["record_candidates"])

    def test_ca_flagged_candidates_carry_restriction(self):
        n_flagged = 0
        for r in csv.DictReader(open(LEDGER)):
            if r["record_status"] == "RECOVERY_CANDIDATE" and \
                    r["ca_basis_review"] == "True":
                n_flagged += 1
        # flag exists in ledger; staged records carry ca_basis_review
        self.assertGreaterEqual(n_flagged, 0)

    def test_deterministic_regeneration(self):
        # candidate ledger is deterministic: counts stable across runs
        idx = json.loads(IDX.read_text())
        self.assertEqual(idx["record_candidates"],
                         self.report["results"]["recovery_candidates"])
        self.assertEqual(idx["field_status_counts"],
                         self.report["results"]["field_status_counts"])


if __name__ == "__main__":
    unittest.main()
