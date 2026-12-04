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
                rel = cr.emit_dataset_partition(Path("."), stage,
                                                name, spec)
                self.assertEqual(rel["admission_state"], "RESEARCH_ONLY")
                self.assertEqual(rel["status"], "research_only")
                self.assertTrue(rel["file"])
                self.assertGreater(rel["records"], 0)

    def test_contract_dataset_files_declared(self):
        expected = {
            "datasets/daily_ohlcv_extension/daily_ohlcv_extension.csv",
            "datasets/turnover_gap_fill/turnover_gap_fill.csv",
            "datasets/lifecycle_unverified_history/"
            "lifecycle_unverified_history.csv",
        }
        self.assertTrue(expected <= set(bc.DATASET_FILES))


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


if __name__ == "__main__":
    unittest.main()
