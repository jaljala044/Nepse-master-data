#!/usr/bin/env python3
"""D01-D05 successor-generation regression tests."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
import canonical_release as cr
import bundle_contract as bc


class TestResearchExtensionPartitions(unittest.TestCase):
    def test_emit_dataset_partition_research_only(self):
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td)
            (stage / "datasets").mkdir()
            for name, spec in cr.RESEARCH_EXTENSION_PRODUCERS.items():
                if name.startswith("agent7_intraday_"):
                    continue
                rel = cr.emit_dataset_partition(Path("."), stage,
                                                name, spec)
                self.assertEqual(rel["admission_state"], "RESEARCH_ONLY")
                self.assertEqual(rel["status"], "research_only")
                self.assertTrue(rel["file"])
                self.assertGreater(rel["records"], 0)

    def test_emit_intraday_partition_streaming(self):
        import gzip
        rows = [
            ["date", "symbol", "source", "interval", "bucket_min",
             "open", "high", "low", "close", "volume", "turnover",
             "txn_count", "first_time", "last_time", "evidence",
             "ambiguous_ties"],
            ["2026-08-12", "NABIL", "hf", "SESSION", "0", "551.00",
             "555.00", "549.00", "550.00", "27049", "14895725.40",
             "340", "10:46:00.000000", "14:59:45.000000",
             "T13_VERIFIED", "0"],
            ["2026-08-12", "NABIL", "hf", "5m", "645", "551.00",
             "551.00", "551.00", "551.00", "20", "11020.00", "2",
             "10:46:00.000000", "10:46:00.000000", "T13_VERIFIED", "1"],
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d = root / "evidence" / "t17_intraday"
            d.mkdir(parents=True)
            with gzip.open(d / "2026-08-12__hf.csv.gz", "wt",
                           newline="") as f:
                w = csv.writer(f)
                w.writerows(rows)
            stage = root / "stage"
            (stage / "datasets").mkdir(parents=True)
            spec = cr.RESEARCH_EXTENSION_PRODUCERS[
                "agent7_intraday_session"]
            rel = cr.emit_dataset_partition(root, stage,
                                            "agent7_intraday_session",
                                            spec)
            self.assertEqual(rel["records"], 1)
            self.assertEqual(rel["admission_state"], "RESEARCH_ONLY")
            out = (stage / rel["file"]).read_text()
            self.assertIn("SESSION", out)
            self.assertNotIn(",5m,", out)
            missing = cr.RESEARCH_EXTENSION_PRODUCERS[
                "agent7_intraday_1m"]
            rel1m = cr.emit_dataset_partition(root, stage,
                                              "agent7_intraday_1m",
                                              missing)
            self.assertEqual(rel1m["status"], "unavailable")
            self.assertEqual(rel1m["admission_state"], "BLOCKED")

    def test_contract_dataset_files_declared(self):
        expected = {
            "datasets/daily_ohlcv_extension/daily_ohlcv_extension.csv",
            "datasets/turnover_gap_fill/turnover_gap_fill.csv",
            "datasets/lifecycle_unverified_history/"
            "lifecycle_unverified_history.csv",
            "datasets/effective_dated_security_master/"
            "effective_dated_security_master.csv",
            "datasets/agent6_deduplicated_history/"
            "agent6_deduplicated_history.csv",
            "datasets/agent6_floorsheet_reconstructed_ohlcv/"
            "agent6_floorsheet_reconstructed_ohlcv.csv",
            "datasets/broker_daily_p346/broker_daily_p346.csv",
            "datasets/broker_window_p346/broker_window_p346.csv",
            "datasets/ca_clearance_records/ca_clearance_records.csv",
            "datasets/ca_clearance_events/ca_clearance_events.csv",
        }
        self.assertTrue(expected <= set(bc.DATASET_FILES))
        self.assertEqual(
            set(bc.DATASET_INTRADAY_FILES),
            {"datasets/agent7_intraday_session/agent7_intraday_session.csv",
             "datasets/agent7_intraday_5m/agent7_intraday_5m.csv",
             "datasets/agent7_intraday_15m/agent7_intraday_15m.csv",
             "datasets/agent7_intraday_30m/agent7_intraday_30m.csv",
             "datasets/agent7_intraday_60m/agent7_intraday_60m.csv"})


class TestSuccessorEvidenceArtifacts(unittest.TestCase):
    def test_d01_d02_validation_ok(self):
        doc = json.loads(Path(
            "evidence/successor_input_validation_d01_d02_2026-12-04.json"
        ).read_text())
        self.assertTrue(doc["ok"], doc.get("errors"))
        self.assertEqual(doc["checks"]["g04_turnover"]["rows"], 1426)
        self.assertEqual(doc["checks"]["l4ext"]["rows"], 7370)

    def test_d03_all_667_remain_restricted(self):
        rows = list(csv.DictReader(open(
            "evidence/d03_ca667_reassessment_2026-12-04.csv")))
        self.assertEqual(len(rows), 667)
        self.assertTrue(all(r["restriction_status"] == "REMAINS_RESTRICTED"
                            for r in rows))
        self.assertTrue(all(r["admitted_records"] == "0" for r in rows))

    def test_d04_covers_77_unverified_including_nabil(self):
        doc = json.loads(Path(
            "evidence/d04_lifecycle_unverified_chukul_history_2026-12-04.json"
        ).read_text())
        self.assertEqual(doc["cohort"]["symbols"], 77)
        self.assertEqual(doc["cohort"]["rows"], 8467)
        self.assertEqual(doc["cohort"]["nabil_rows"], 112)
        self.assertEqual(doc["admitted_records"], 0)

    def test_final_dedup_history_bundle(self):
        doc = json.loads(Path(
            "evidence/agent8_deduplicated_research_history_2026-12-04.json"
        ).read_text())
        self.assertEqual(doc["admitted_records"], 0)
        self.assertEqual(doc["deduplication"]["rows"], 177974)
        self.assertEqual(doc["deduplication"]["symbols"], 258)
        self.assertEqual(doc["deduplication"]["dates"], 2715)
        self.assertEqual(doc["deduplication"]["overlap_keys_nu_vs_historydata"],
                         8467)
        self.assertEqual(doc["deduplication"]["overlap_value_diffs"], 0)
        self.assertEqual(doc["nabil_rows"], 1677)
        self.assertEqual(doc["adbl_rows"], 2709)
        self.assertEqual(doc["geometry_counts"]["GEOMETRY_FAIL"], 4490)

    def test_agent10_ca_clearance_events(self):
        doc = json.loads(Path(
            "evidence/agent10_ca_clearance_events_2026-12-03.json"
        ).read_text())
        self.assertEqual(doc["admitted_records"], 0)
        self.assertEqual(doc["records"], 667)
        self.assertEqual(doc["events"], 901)
        self.assertEqual(doc["record_decision_counts"]
                         ["VERIFIED_DISTRIBUTION_EVENT"], 27)

    def test_research_membership_reconciliation(self):
        doc = json.loads(Path(
            "evidence/agent8_research_membership_reconciliation_"
            "2026-12-05.json").read_text())
        self.assertEqual(doc["admitted_records"], 0)
        self.assertEqual(doc["status"], "READY_FOR_INDEPENDENT_REVIEW")
        self.assertEqual(doc["errors"], [])
        pku = doc["price_key_universe"]
        self.assertEqual(pku["nonuniverse_price_histories_rows"], 159442)
        self.assertEqual(pku["historydata_recovered_rows"], 26999)
        self.assertEqual(pku["overlap_keys_nu_vs_historydata"], 8467)
        self.assertEqual(pku["distinct_price_keys"], 177974)
        self.assertEqual(pku["emitted_rows"], 177974)
        self.assertEqual(pku["emitted_unique_keys"], 177974)
        recon = doc["floorsheet_reconstructed_membership"]
        self.assertEqual(recon["rows"], 35287)
        self.assertEqual(recon["overlap_with_dedup_price_keys"], 26999)
        self.assertTrue(recon["overlap_equals_historydata_recovered_keys"])
        lc = doc["lifecycle_unverified_membership"]
        self.assertEqual(lc["rows"], 8467)
        self.assertTrue(lc["all_keys_subset_of_dedup"])
        self.assertTrue(lc["all_keys_subset_of_floorsheet_recon"])
        restr = doc["floorsheet_restricted_membership"]
        self.assertEqual(restr["total_rows"], 636)
        self.assertEqual(restr["unique_symbol_date_keys"], 636)
        self.assertEqual(restr["keys_in_dedup_price_universe"], 470)
        self.assertEqual(restr["floorsheet_only_keys"], 166)
        self.assertEqual(restr["dates"],
                         {"2024-03-10": 304, "2024-08-01": 332})

    def test_final_inputs_manifest_heads(self):
        doc = json.loads(Path(
            "evidence/final_unified_generation_inputs_2026-12-04.json"
        ).read_text())
        heads = doc["producer_heads"]
        self.assertEqual(heads["agent1"]["commit"], "05eeadee")
        self.assertEqual(heads["agent5"]["commit"], "f3ef4208")
        self.assertEqual(heads["agent6"]["commit"], "756f4b80")
        self.assertEqual(heads["agent7"]["commit"], "4deac474")
        self.assertEqual(heads["agent10"]["commit"], "b4f47a1b")
        self.assertEqual(heads["agent2"]["commit"], "77d06701")
        self.assertEqual(heads["agent4"]["commit"], "5ee68cc8")
        self.assertIn("evidence/t17_intraday_manifest.json", doc["inputs"])
        self.assertIn(
            "evidence/captures/p_agent4_agent2_ocr_handoff_2026-12-03/"
            "handoff_index.json", doc["inputs"])
        self.assertEqual(doc["admitted_records"], 0)
        p346 = doc["p346_payload_candidates"]
        self.assertEqual(len(p346), 23)
        self.assertEqual(p346["p335_recovered_broker_daily"]["integration"],
                         "emitted_dataset_partition")
        self.assertEqual(p346["p346_broker_window_exact"]["integration"],
                         "emitted_dataset_partition")
        self.assertEqual(
            p346["p335_recovered_broker_symbol_daily"]["integration"],
            "external_release_asset")
        self.assertFalse(p346["p335_recovered_broker_symbol_daily"]
                         ["hash_verified"])
        self.assertTrue(all(
            c["hash_verified"] for k, c in p346.items()
            if k != "p335_recovered_broker_symbol_daily"))


if __name__ == "__main__":
    unittest.main()
