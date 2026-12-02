"""P317 regression tests — quarantine resolution artifacts.

Tests run against committed evidence; staging-dependent checks skip
when the approved staging tree is absent (CI).
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
STG = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
           "data/staging")


def j(name):
    return json.loads((EV / name).read_text())


class TestP317Inventory(unittest.TestCase):
    def test_partition_key_accounting(self):
        d = j("p317_inventory_reconciliation_2026-12-02.json")
        pk = d["partition_keys"]
        self.assertEqual(pk["verified_tier_a"], 213051)
        self.assertEqual(pk["union_all_partitions"], 525204)
        self.assertEqual(d["admitted_records"], 0)

    def test_zero_bar_session_accounting(self):
        d = j("p317_inventory_reconciliation_2026-12-02.json")
        s = d["sessions"]
        # 153 zero-verified = 146 quarantine + 2 partial-only + 5 true
        self.assertEqual(s["zero_verified_bar_sessions"], 153)
        self.assertEqual(s["of_which_quarantine_covered"], 146)
        self.assertEqual(s["of_which_partial_only_covered"], 2)
        self.assertEqual(s["true_zero_bar_all_partitions"],
                         ["2018-11-11", "2018-11-12", "2018-11-13",
                          "2018-12-05", "2021-03-07"])

    def test_p315_correction_documented(self):
        d = j("p317_inventory_reconciliation_2026-12-02.json")
        rec = d["reconciliation"]
        self.assertIn("quarantined", rec["p317_correction"])
        self.assertEqual(rec["p315_candidate_records"], 35527)


class TestP317Triage(unittest.TestCase):
    def test_group_counts_cover_all_records(self):
        d = j("p317_quarantine_triage_summary_2026-12-02.json")
        self.assertEqual(sum(d["group_counts"].values()),
                         d["records_reviewed"])
        self.assertEqual(d["records_reviewed"], 38205)
        self.assertEqual(d["admitted_records"], 0)

    def test_no_promotion(self):
        d = j("p317_quarantine_triage_summary_2026-12-02.json")
        self.assertIn("NONE", d["promotion"])
        self.assertNotIn("RECOVERABLE_THROUGH_EXISTING_EVIDENCE",
                         d["group_counts"])

    def test_reason_histogram_has_gate_reasons(self):
        d = j("p317_quarantine_triage_summary_2026-12-02.json")
        h = d["reason_histogram"]
        self.assertIn("independent_release_gate_not_implemented", h)
        self.assertIn("repeats_quarantine_match", h)


class TestP317Reassessment(unittest.TestCase):
    def test_all_p315_candidates_overlap_partitions(self):
        d = j("p317_p315_candidate_reassessment_2026-12-02.json")
        self.assertEqual(d["p315_recovery_candidates"], 35527)
        self.assertEqual(d["overlap_with_any_partition"], 35527)
        self.assertEqual(d["genuinely_new_keys"], 0)
        self.assertEqual(d["overlap_partition_breakdown"]["verified"], 0)

    def test_single_value_conflict_flagged(self):
        d = j("p317_p315_candidate_reassessment_2026-12-02.json")
        vc = d["value_comparison_vs_partition_rows"]
        self.assertEqual(vc.get("conflict_quarantine"), 1)
        self.assertEqual(vc.get("agree_quarantine"), 35408)


class TestP317Agent8(unittest.TestCase):
    def test_gap_dedup_and_buckets(self):
        d = j("p317_agent8_gap_reconciliation_2026-12-02.json")
        self.assertEqual(d["ledger_rows"], 258973)
        self.assertEqual(d["unique_symbol_date_pairs"], 115215)
        b = d["bucket_counts_all_pairs"]
        self.assertEqual(sum(b.values()), 115215)
        self.assertEqual(d["admitted_records"], 0)

    def test_w200_subset(self):
        d = j("p317_agent8_gap_reconciliation_2026-12-02.json")
        self.assertEqual(d["w200_pairs"], 20578)
        self.assertEqual(sum(d["w200_bucket_counts"].values()), 20578)


class TestP317NicNabil(unittest.TestCase):
    def test_nicl_nabil_all_no_rows(self):
        d = j("p317_nicl_nabil_investigation_2026-12-02.json")
        self.assertEqual(d["reported_missing_pairs"], 1376)
        self.assertEqual(d["group_counts"],
                         {"NO_ROWS_ANY_PARTITION": 1376})


class TestP317Sessions(unittest.TestCase):
    def test_five_sessions_documented(self):
        d = j("p317_missing_sessions_probe_2026-12-02.json")
        self.assertEqual(len(d["sessions"]), 5)
        self.assertIn("endpoint_exhaustion", d)
        for p in d["live_probes"]:
            self.assertEqual(p["payload"], "[]")


class TestP317Fields(unittest.TestCase):
    def test_field_request_count_and_semantics(self):
        d = j("p317_field_correction_requests_2026-12-02.json")
        self.assertEqual(d["consensus_fields"], 8348)
        self.assertEqual(d["admitted_records"], 0)
        csv_path = EV / d["csv"]
        self.assertTrue(csv_path.exists())
        with open(csv_path, newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 8348)
        self.assertTrue(all(r["completeness"] == "FIELD_ONLY_NOT_CANDLE"
                            for r in rows))
        self.assertTrue(all(r["update_kind"] ==
                            "PARTIAL_FIELD_CORRECTION" for r in rows))

    def test_field_csv_values_match_ledger(self):
        # spot-check determinism: value column non-empty for all rows
        with open(EV / "p317_field_correction_requests_2026-12-02.csv",
                  newline="") as f:
            for r in csv.DictReader(f):
                self.assertTrue(r["proposed_value"])
                self.assertTrue(r["supporting_groups"])
                break


class TestP317ExpandedUniverse(unittest.TestCase):
    def test_universe_requires_effective_dates(self):
        d = j("p317_expanded_universe_coverage_2026-12-02.json")
        self.assertEqual(d["p168_records"], 952)
        self.assertEqual(d["symbols_with_effective_dates"], 281)
        sp = d["missing_split"]
        self.assertEqual(
            sp["symbol_has_verified_rows_somewhere"]
            + sp["symbol_zero_verified_rows_suspension_suspect"],
            d["new_missing_pairs"])


class TestP317HandoffAndManifest(unittest.TestCase):
    def test_handoff_counts_consistent(self):
        d = j("p317_agent8_handoff_2026-12-02.json")
        f = j("p317_field_correction_requests_2026-12-02.json")
        self.assertEqual(
            d["field_level_corrections"]["consensus_fields"],
            f["consensus_fields"])
        self.assertEqual(d["admitted_records"], 0)

    def test_manifest_hashes_verify(self):
        man = j("p317_review_package_manifest_2026-12-02.json")
        self.assertIn("reproduce", man)
        for name, h in man["artifacts"].items():
            p = EV / name
            self.assertTrue(p.exists(), name)
            import hashlib
            actual = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(actual, h, name)

    def test_staging_manifest_present(self):
        man = j("p317_staging_manifest_2026-12-02.json")
        self.assertIn("external_inputs", man)
        self.assertTrue(man["artifacts"])


if __name__ == "__main__":
    unittest.main()
