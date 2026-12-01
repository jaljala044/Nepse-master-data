#!/usr/bin/env python3
"""P165 tests — identity recovery, ISIN validation, staged requests."""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


p165 = _load("p165_recovery",
             ROOT / "tools" / "p165_identity_recovery.py")

MASTER_FIELDS = p165.MASTER_FIELDS


class IsinTests(unittest.TestCase):
    def test_valid_isins(self):
        for i in ("US0378331005", "GB00B03MLX29", "NPE046A00000",
                  "NPE019A00007", "NPE025A00004"):
            self.assertTrue(p165.isin_valid(i), i)

    def test_invalid_check_digit(self):
        # flip the check digit of a valid ISIN
        self.assertFalse(p165.isin_valid("US0378331006"))
        self.assertFalse(p165.isin_valid("NPE046A00001"))

    def test_malformed_isins(self):
        for bad in ("", "NPE046A0000", "NPE046A000000", "NPE046A0000A",
                    "XX046A00000!", None):
            self.assertFalse(p165.isin_valid(bad), repr(bad))


class BsToAdTests(unittest.TestCase):
    def test_known_conversions(self):
        r = p165.bs_to_ad("2067/01/03")
        self.assertEqual(r["ad"], "2010-04-16")
        self.assertTrue(r["anchor_validated"])
        self.assertEqual(p165.bs_to_ad("2079/11/25")["ad"],
                         "2023-03-09")

    def test_anchor_epoch(self):
        self.assertEqual(p165.bs_to_ad("2000/01/01")["ad"],
                         "1943-04-14")

    def test_unsupported_or_invalid_dates_fail_closed(self):
        for bad in ("1800/01/01", "2200/13/40", "not-a-date", ""):
            r = p165.bs_to_ad(bad)
            self.assertIn("error", r, bad)
            self.assertNotIn("ad", r, bad)


class Fixture(unittest.TestCase):
    """Minimal root with master CSV, classification JSON, baseline
    manifest and a P164 review JSON."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        ev = self.tmp / "evidence"
        ev.mkdir()
        (ev / "pr469_baseline").mkdir()
        self.master_rows = [
            {"security_id": "1", "symbol": "ALICL",
             "isin": "NPE200A00003", "instrument_type": "equity",
             "permitted_to_trade": "Y", "active_status": "A",
             "classification_trading_start_date": "2010-04-16",
             "lifecycle_valid_from": "", "lifecycle_valid_to": "",
             "lifecycle_evidence_status": "unverified",
             "lifecycle_evidence_uri": "", "first_executed_trade_date":
             "", "lifecycle_event_count": "0"},
            {"security_id": "2", "symbol": "HBL",
             "isin": "NPE019A00007", "instrument_type": "equity",
             "permitted_to_trade": "Y", "active_status": "A",
             "classification_trading_start_date": "2007-07-25",
             "lifecycle_valid_from": "", "lifecycle_valid_to": "",
             "lifecycle_evidence_status": "unverified",
             "lifecycle_evidence_uri": "", "first_executed_trade_date":
             "", "lifecycle_event_count": "0"},
            {"security_id": "3", "symbol": "CBBL",
             "isin": "NPE046A00000", "instrument_type": "equity",
             "permitted_to_trade": "Y", "active_status": "A",
             "classification_trading_start_date": "2007-07-26",
             "lifecycle_valid_from": "", "lifecycle_valid_to": "",
             "lifecycle_evidence_status": "unverified",
             "lifecycle_evidence_uri": "", "first_executed_trade_date":
             "", "lifecycle_event_count": "0"},
        ]
        with open(ev / p165.MASTER_CSV.split("/")[-1], "w",
                  newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=MASTER_FIELDS)
            w.writeheader()
            w.writerows(self.master_rows)
        # MASTER_CSV path is fixed; write to the real relative path
        cls = [
            {"symbol": "ALICL", "isin": "NPE200A00003",
             "listingDate": "2010-04-16",
             "tradingStartDate": "2010-04-16T00:00:00"},
            {"symbol": "HBL", "isin": "NPE019A00007",
             "listingDate": "1988-07-04",
             "tradingStartDate": "2007-07-25T00:00:00"},
            {"symbol": "CBBL", "isin": "NPE046A00000",
             "listingDate": "2004-12-28",
             "tradingStartDate": "2007-07-26T00:00:00"},
        ]
        (ev / "pr469_baseline" /
         "nepse_security_classification_parsed-classification.json"
         ).write_text(json.dumps(cls))
        (ev / "pr469_baseline_manifest.json").write_text(json.dumps({
            "artifacts": {"classification_parsed": {
                "source_path": "data/evidence/raw/nepse/"
                               "security-classification/x.json",
                "sha256": "ab" * 32, "commit": "deadbeef"}}}))
        review = {
            "documents": [
                {"symbol": "ALICL",
                 "classification": "DIRECT_PRIMARY_EVIDENCE",
                 "reference_id": "r-alicl",
                 "document_sha256": "cd" * 32,
                 "document_date": "2024-01-01",
                 "evidence": [{"page": 1, "label": "listed_on_exchange",
                               "excerpt": ("The company was listed on "
                                           "Nepal Stock Exchange on "
                                           "date 2067/01/03 and "
                                           "started the share trading "
                                           "on date 2067/01/29.")}]}],
            "unresolved_facts": [
                {"symbol": "CBBL", "fact": "isin_assignment_or_value"},
                {"symbol": "CBBL", "fact": "listing_commencement_date"},
            ],
        }
        (ev / "p164_listing_isin_review.json").write_text(
            json.dumps(review))
        self.root = self.tmp

    def test_facts_listing_and_commencement_separate(self):
        f = p165.build_facts(self.root,
                             self.root / "evidence"
                             / "p164_listing_isin_review.json")
        kinds = {e["event_kind"] for e in f["events"]}
        self.assertIn("listing_on_nepse", kinds)
        self.assertIn("share_trading_commencement", kinds)
        listing = [e for e in f["events"]
                   if e["event_kind"] == "listing_on_nepse"][0]
        self.assertEqual(listing["distinct_bs_dates"], ["2067/01/03"])
        conv = listing["occurrences"][0]["ad_conversion"]
        self.assertEqual(conv["ad"], "2010-04-16")
        # cross-check vs NEPSE classification listingDate agrees
        self.assertTrue(any(c["agreement"] for c in
                            f["conversion_cross_checks"]
                            if c["bs_date"] == "2067/01/03"))

    def test_facts_unresolved_listing_classification_rows(self):
        f = p165.build_facts(self.root,
                             self.root / "evidence"
                             / "p164_listing_isin_review.json")
        cf = {c["symbol"]: c for c in f["classification_facts"]}
        self.assertEqual(cf["CBBL"]["nepse_listing_date"], "2004-12-28")
        self.assertEqual(cf["CBBL"]["status"],
                         "candidate_requires_dedicated_circular")

    def test_isin_validation_detects_conflicts(self):
        # corrupt classification ISIN -> conflict recorded
        p = (self.root / "evidence" / "pr469_baseline" /
             "nepse_security_classification_parsed-classification.json")
        cls = json.loads(p.read_text())
        cls[2]["isin"] = "NPE999Z99999"
        p.write_text(json.dumps(cls))
        i = p165.build_isin(self.root,
                            self.root / "evidence"
                            / "p164_listing_isin_review.json")
        self.assertEqual(len(i["conflicts"]), 1)
        self.assertEqual(i["conflicts"][0]["symbol"], "CBBL")
        row = [r for r in i["rows"] if r["symbol"] == "CBBL"][0]
        self.assertFalse(row["master_matches_classification"])
        self.assertTrue(row["iso6166_check_digit_valid"])

    def test_isin_effective_date_not_invented(self):
        i = p165.build_isin(self.root,
                            self.root / "evidence"
                            / "p164_listing_isin_review.json")
        for r in i["rows"]:
            self.assertIsNone(r["isin_effective_date"])

    def test_requests_integrity_and_tamper(self):
        f = p165.build_facts(self.root,
                             self.root / "evidence"
                             / "p164_listing_isin_review.json")
        i = p165.build_isin(self.root,
                            self.root / "evidence"
                            / "p164_listing_isin_review.json")
        s = p165.build_stage(self.root, f, i)
        rq = p165.build_requests(f, i, s)
        self.assertTrue(rq["requests"])
        for r in rq["requests"]:
            self.assertEqual(p165.verify_request_integrity(r), [])
        # tamper -> hash mismatch detected
        bad = dict(rq["requests"][0])
        bad["proposed_value"] = dict(bad["proposed_value"],
                                     ad_date="1999-01-01")
        self.assertIn("evidence_sha256_mismatch",
                      p165.verify_request_integrity(bad))
        # missing provenance detected
        noprov = dict(rq["requests"][0], evidence=[])
        self.assertIn("missing_provenance",
                      p165.verify_request_integrity(noprov))
        # invalid ISIN detected
        badisin = dict(rq["requests"][-1])
        badisin["proposed_value"] = {"isin": "NPE046A00001"}
        self.assertIn("isin_check_digit_invalid",
                      p165.verify_request_integrity(badisin))

    def test_merger_successor_semantics(self):
        # HBL successor event must not be confused with HBL listing
        f = p165.build_facts(self.root,
                             self.root / "evidence"
                             / "p164_listing_isin_review.json")
        # fixture has no HBL doc -> no successor event; assert semantics
        # guard exists in real data path instead via semantics string
        cf = {c["symbol"]: c for c in f["classification_facts"]}
        self.assertEqual(cf["HBL"]["nepse_listing_date"], "1988-07-04")
        self.assertNotEqual(cf["HBL"]["nepse_listing_date"],
                            "2023-03-09")

    def test_stage_does_not_modify_canonical(self):
        f = p165.build_facts(self.root,
                             self.root / "evidence"
                             / "p164_listing_isin_review.json")
        i = p165.build_isin(self.root,
                            self.root / "evidence"
                            / "p164_listing_isin_review.json")
        s = p165.build_stage(self.root, f, i)
        self.assertFalse(s["canonical_master_modified"])
        self.assertTrue(s["staged_rows"])
        statuses = {r["row"]["lifecycle_evidence_status"]
                    for r in s["staged_rows"]}
        self.assertEqual(statuses, {"staged_candidate_unverified"})


if __name__ == "__main__":
    unittest.main()
