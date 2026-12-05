#!/usr/bin/env python3
"""Invariant tests for the CA certification-closure registers.
Reads the committed evidence artifacts — CI-safe."""
import csv
import json
import unittest
from pathlib import Path

EVID = Path(__file__).parent / "evidence"
STAMP = "2026-12-03"


def rows(name):
    p = EVID / f"agent10_ca_{name}_{STAMP}.csv"
    if not p.exists():
        return []
    return list(csv.DictReader(p.open()))


class CertificationRegisterTest(unittest.TestCase):
    def test_register_exists_and_nonempty(self):
        self.assertTrue(rows("certification_register"))

    def test_all_rows_fail_closed(self):
        for r in rows("certification_register"):
            self.assertEqual(r["admitted_records"], "0")
            self.assertEqual(
                r["adjustment_eligibility"],
                "NOT_ELIGIBLE_PENDING_OWNER_APPROVAL")
            self.assertEqual(
                r["admission_eligibility"],
                "NOT_ADMISSION_CANDIDATE")
            self.assertEqual(
                r["approval_status"], "DECLARED_UNATTESTED")

    def test_identity_and_single_app(self):
        for r in rows("certification_register"):
            self.assertEqual(
                r["instrument_identity_verified"], "YES")
            self.assertEqual(r["distinct_application_ids"], "1")
            self.assertTrue(r["source_doc_sha256"])

    def test_units_serialized(self):
        for r in rows("certification_register"):
            units = json.loads(r["normalized_units"])
            self.assertTrue(units)
            for f, u in units.items():
                self.assertIn(u["unit"],
                              ("percent",
                               "x100_shares_per_share"))


class DiscrepancyRegisterTest(unittest.TestCase):
    def test_all_quarantined(self):
        rs = rows("discrepancy_register")
        self.assertTrue(rs)
        for r in rs:
            self.assertTrue(r["disposition"].startswith(
                "QUARANTINED"))
            self.assertEqual(r["admitted_records"], "0")


class ZeroDistributionTest(unittest.TestCase):
    def test_no_verified_zeros_from_missing_fields(self):
        for r in rows("zero_distribution_review"):
            self.assertEqual(r["admitted_records"], "0")
            if r["zero_class"] == "NO_DISTRIBUTION_FIELDS_DECLARED":
                self.assertIn("NOT_A_VERIFIED_ZERO",
                              r["disposition"])
            self.assertNotEqual(r["zero_class"],
                                "VERIFIED_ZERO")


if __name__ == "__main__":
    unittest.main()
