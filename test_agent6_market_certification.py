"""Regression pins for market certification outputs."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
STAMP = "2026-12-01"


class MarketCertificationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cert = json.loads(
            (EV / f"agent6_market_certification_{STAMP}.json").read_text())
        cls.manifest = json.loads(
            (EV / "agent6_producer_file_manifest_v1.json").read_text())
        cls.certs = list(csv.DictReader(
            open(EV / f"agent6_index_certification_{STAMP}.csv")))
        cls.conflicts = list(csv.DictReader(
            open(EV / f"agent6_index_conflicts_{STAMP}.csv")))
        cls.gaps = list(csv.DictReader(
            open(EV / f"agent6_index_gap_classification_{STAMP}.csv")))
        cls.rot = list(csv.DictReader(
            open(EV / f"agent6_sector_rotation_classification_{STAMP}.csv")))
        cls.health = list(csv.DictReader(
            open(EV / f"agent6_market_health_inputs_v2_{STAMP}.csv")))

    def test_admitted_zero(self):
        self.assertEqual(self.cert["admitted_records"], 0)
        self.assertFalse(self.cert["production_activation"])

    def test_certification_covers_view(self):
        view_rows = sum(1 for _ in csv.DictReader(open(
            ROOT / "research/sector_index/"
            "sector_index_research_view_2015_2026.csv")))
        self.assertEqual(len(self.certs), view_rows)
        classes = {r["certified"] for r in self.certs}
        self.assertIn("GEOMETRY_OK", classes)
        self.assertIn("SEMANTIC_CLOSE_OUTSIDE_RANGE_FLAGGED", classes)
        # conflicts preserved, never silently resolved
        self.assertEqual(len(self.conflicts), 3)
        for c in self.conflicts:
            self.assertIn("PRESERVED", c["resolution"])

    def test_file_manifest_complete(self):
        self.assertGreater(self.manifest["file_count"], 2000)
        self.assertEqual(self.manifest["missing_local"], [])
        self.assertEqual(len(self.manifest["aggregate_sha256"]), 64)
        for e in self.manifest["files"][:20]:
            self.assertEqual(len(e["sha256"]), 64)

    def test_gap_classification_totals(self):
        self.assertEqual(len(self.gaps), 365)
        counts = {}
        for g in self.gaps:
            counts[g["classification"]] = \
                counts.get(g["classification"], 0) + 1
        self.assertEqual(counts["PRE_INCEPTION"], 127)
        self.assertEqual(counts["UNRESOLVED_MULTI_SOURCE_ABSENT"], 171)

    def test_rotation_excludes_benchmarks(self):
        sectors = {r["sector"] for r in self.rot}
        for b in ("NEPSE Index", "Float Index", "Sensitive Index",
                  "Sensitive Float Index"):
            self.assertNotIn(b, sectors)
        classes = {r["class"] for r in self.rot}
        self.assertEqual(classes, {"LEADING", "IMPROVING", "NEUTRAL",
                                   "WEAKENING", "LAGGING"})

    def test_health_v2_availability_semantics(self):
        self.assertGreater(len(self.health), 2500)
        self.assertTrue(all(r["date"] >= "2015-01-01"
                            for r in self.health))
        for r in self.health:
            self.assertIn(r["trend_availability"], ("OK", "WARMUP"))
            if r["breadth_availability"] == "UNAVAILABLE":
                self.assertEqual(r["breadth_confidence"], "")
            self.assertNotEqual(r["turnover_availability"], "")


if __name__ == "__main__":
    unittest.main()
