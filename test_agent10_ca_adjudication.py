#!/usr/bin/env python3
"""Regression tests for agent10_ca_final_adjudication.py."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load("agent10_ca_final_adjudication")

    def test_amount_corroboration(self):
        facts = {"percents": [{"value": "10", "page": 1, "raw": "x"},
                              {"value": "5", "page": 1, "raw": "y"}],
                 "dates": [], "book_close_mentioned": False,
                 "effective_mentioned": False}
        self.assertEqual(self.m.amounts_corroborate(
            facts, {"cashDividend": 10.0, "bonusShare": 5.0}),
            "AMOUNTS_CORROBORATED")
        self.assertEqual(self.m.amounts_corroborate(
            facts, {"cashDividend": 25.0}),
            "AMOUNTS_NOT_FOUND_IN_OCR")
        self.assertEqual(self.m.amounts_corroborate(facts, {}),
                         "NO_DECLARED_AMOUNTS")


class AdjudicationArtifact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = EVID / f"agent10_ca_adjudication_{STAMP}.json"
        if not p.exists():
            raise unittest.SkipTest("run adjudication tool first")
        cls.d = json.loads(p.read_text())

    def test_record_count(self):
        self.assertEqual(len(self.d["records"]), 667)

    def test_tiers_sum(self):
        self.assertEqual(sum(self.d["adjudication_tiers"].values()),
                         667)

    def test_verified_subset(self):
        self.assertGreaterEqual(
            self.d["adjudication_tiers"].get(
                "PRIMARY_DOC_VERIFIED", 0), 1)

    def test_nothing_cleared(self):
        self.assertEqual(self.d["admitted_records"], 0)
        self.assertEqual(self.d["verification_status"],
                         "UNVERIFIED_OCR_REVIEW")
        for r in self.d["records"][:30]:
            self.assertEqual(r["admitted_records"], 0)

    def test_merger_reconciliation(self):
        mc = self.d["merger_reconciliation"]["counts"]
        self.assertEqual(sum(mc.values()), 38)


if __name__ == "__main__":
    unittest.main()
