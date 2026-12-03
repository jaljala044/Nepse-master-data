"""Regression pins for sharesansar index acquisition + research view."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
VIEW = ROOT / "research/sector_index/sector_index_research_view_2015_2026.csv"


class SharesansarAcquisitionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(
            (EV / "agent6_sharesansar_index_acquisition_2026-12-01.json")
            .read_text())
        cls.records = list(csv.DictReader(
            open(EV / "agent6_sharesansar_index_records_2026-12-01.csv")))

    def test_manifest_contract(self):
        self.assertEqual(self.manifest["admitted_records"], 0)
        self.assertGreater(self.manifest["chunks_fetched"], 0)
        self.assertGreater(self.manifest["records_total"], 0)

    def test_raw_payloads_hashed(self):
        # staging dir is gitignored/local-only — verify hashes when present
        raw = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
                   "nepse-master-data/data/staging/sharesansar_index_history")
        if not raw.exists():
            self.skipTest("local staging archive not present")
        files = list(raw.glob("idx*_*.json"))
        self.assertGreater(len(files), 50)
        for f in files[:10]:
            p = json.loads(f.read_text())
            self.assertEqual(len(p["sha256"]), 64)
            self.assertIn("retrieved_utc", p)
            self.assertIn("data", p)

    def test_overlap_agreement_high(self):
        self.assertGreaterEqual(
            self.manifest["overlap_agree"],
            self.manifest["overlap_keys"] * 0.95)

    def test_records_schema_and_scope(self):
        for r in self.records[:50]:
            self.assertTrue(r["sector"].endswith(
                ("Index", "SubIndex", "Insurance", "Fund",
                 "Processing")))
            self.assertGreaterEqual(r["date"], "2015-01-01")
            self.assertEqual(len(r["source_file_sha256"]), 64)


class ResearchViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(open(VIEW)))

    def test_scope_boundary(self):
        self.assertTrue(all(r["date"] >= "2015-01-01" for r in self.rows))
        self.assertLessEqual(max(r["date"] for r in self.rows), "2026-12-03")

    def test_unique_keys(self):
        keys = [(r["date"], r["sector"]) for r in self.rows]
        self.assertEqual(len(keys), len(set(keys)))

    def test_candle_geometry(self):
        bad = [r for r in self.rows
               if not (float(r["high"]) >= float(r["low"]) > 0
                       and float(r["open"]) > 0 and float(r["close"]) > 0)]
        self.assertEqual(bad, [])

    def test_acquired_tail_present(self):
        for d in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"):
            tail = [r for r in self.rows if r["date"] == d]
            self.assertGreater(len(tail), 10, d)


if __name__ == "__main__":
    unittest.main()
