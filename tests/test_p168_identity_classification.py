#!/usr/bin/env python3
"""P168 tests — identity classification, integrity, lifecycle."""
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


p168 = _load("p168_id",
             ROOT / "tools" / "p168_identity_classification.py")

MASTER_FIELDS = ["security_id", "symbol", "isin", "instrument_type",
                 "permitted_to_trade", "active_status",
                 "classification_trading_start_date",
                 "lifecycle_valid_from", "lifecycle_valid_to",
                 "lifecycle_evidence_status", "lifecycle_evidence_uri",
                 "first_executed_trade_date", "lifecycle_event_count"]


def _mkroot(tmp: Path):
    ev = tmp / "evidence"
    raw = ev / "p167_security_master_acquisition" / "raw"
    (raw / "nepse").mkdir(parents=True)
    (raw / "cdsc").mkdir(parents=True)
    (ev / "pr469_baseline").mkdir(parents=True)
    with open(ev / "security_identity_lifecycle_master_"
              "2026-11-29.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MASTER_FIELDS)
        w.writeheader()
        w.writerow({"security_id": "1", "symbol": "NABIL",
                    "isin": "NPE001A0000R"})
    (ev / "pr469_baseline" /
     "nepse_security_classification_parsed-classification.json"
     ).write_text("[]")
    return tmp


def _write_minimal_extract(tmp: Path):
    """Two symbols: NABIL (master) + DELISTEDCO (new, no ISIN)."""
    extract = {
        "records": [
            {"symbol": "NABIL", "in_canonical_master": True,
             "master_isin": "NPE001A0000R",
             "master_active_status": "A",
             "fields": {"security_id": "1", "isin": "NPE001A0000R",
                        "instrument_type": "EQ",
                        "active_status": "A", "permitted_to_trade": "Y",
                        "listing_date": "1985-11-24",
                        "trading_start_date": "2007-07-25",
                        "security_name": "Nabil Bank",
                        "company_name": "Nabil Bank Limited",
                        "sector_name": "Commercial Banks"},
             "sources": ["nepse_classification", "nepse_company_list",
                         "cdsc_isinscrip"]},
            {"symbol": "DELISTEDCO", "in_canonical_master": False,
             "master_isin": "", "master_active_status": "",
             "fields": {"security_id": "777",
                        "active_status": "D",
                        "security_name": "Delisted Company",
                        "company_name": "Delisted Company Limited",
                        "sector_name": "Hotels"},
             "sources": ["nepse_security_list"]},
        ],
        "symbols_total": 2, "symbols_in_master": 1,
        "symbols_new_vs_master": 1, "isin_conflicts_vs_master": [],
        "field_conflicts": [],
    }
    (tmp / "evidence" / "p167_security_master_extract.json"
     ).write_text(json.dumps(extract))
    return extract


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.root = _mkroot(self.tmp)
        self.extract = _write_minimal_extract(self.tmp)
        # company list + cdsb pages for classification votes
        raw = (self.root / "evidence"
               / "p167_security_master_acquisition" / "raw")
        (raw / "nepse" / "company_list.json").write_text(json.dumps([
            {"symbol": "NABIL", "companyName": "Nabil Bank Limited",
             "instrumentType": "Equity", "status": "A"},
            {"symbol": "DELISTEDCO",
             "companyName": "Delisted Company Limited",
             "instrumentType": "Equity", "status": "D"}]))
        (raw / "cdsc" / "isinscrip_page_001.html").write_text(
            "<table><tr><td>1</td><td>NABIL BANK</td><td>NABIL</td>"
            "<td>NPE001A0000R</td><td>ORDINARY SHARE</td></tr></table>")


class ClassificationTests(Fixture):
    def test_instrument_classes(self):
        c = p168.classify_instruments(self.root)
        by = {r["symbol"]: r for r in c["records"]}
        self.assertEqual(by["NABIL"]["instrument_class"],
                         "ordinary_equity")
        self.assertGreaterEqual(by["NABIL"]["authoritative_votes"], 2)
        # DELISTEDCO: company list says Equity -> ordinary_equity
        self.assertEqual(by["DELISTEDCO"]["instrument_class"],
                         "ordinary_equity")

    def test_conflicting_authoritative_sources_unclassified(self):
        raw = (self.root / "evidence"
               / "p167_security_master_acquisition" / "raw")
        # make CDSC say DEBENTURE while company list says Equity
        (raw / "cdsc" / "isinscrip_page_001.html").write_text(
            "<table><tr><td>1</td><td>NABIL BANK</td><td>NABIL</td>"
            "<td>NPE001A0000R</td><td>ORDINARY SHARE</td></tr>"
            "<tr><td>2</td><td>DELISTED CO DEB</td><td>DELISTEDCO</td>"
            "<td>NPE777A0000X</td><td>DEBENTURE</td></tr></table>")
        e = json.loads((self.root / "evidence"
                        / "p167_security_master_extract.json")
                       .read_text())
        for r in e["records"]:
            if r["symbol"] == "DELISTEDCO":
                r["fields"]["isin"] = "NPE777A0000X"
        (self.root / "evidence"
         / "p167_security_master_extract.json").write_text(
            json.dumps(e))
        c = p168.classify_instruments(self.root)
        by = {r["symbol"]: r for r in c["records"]}
        self.assertEqual(by["DELISTEDCO"]["instrument_class"],
                         "unclassified")
        self.assertEqual(by["DELISTEDCO"]["class_basis"],
                         ["conflicting_authoritative_sources"])

    def test_no_suffix_only_classification(self):
        # a symbol ending in 'P' with no authoritative metadata must
        # NOT be classified promoter/preference by suffix
        e = json.loads((self.root / "evidence"
                        / "p167_security_master_extract.json")
                       .read_text())
        e["records"].append({
            "symbol": "FOOP", "in_canonical_master": False,
            "master_isin": "", "master_active_status": "",
            "fields": {"security_id": "888",
                       "active_status": "D",
                       "security_name": "Foo Limited"},
            "sources": ["nepse_security_list"]})
        (self.root / "evidence"
         / "p167_security_master_extract.json").write_text(json.dumps(e))
        c = p168.classify_instruments(self.root)
        by = {r["symbol"]: r for r in c["records"]}
        self.assertEqual(by["FOOP"]["instrument_class"], "unclassified")


class IdentityTests(Fixture):
    def test_stable_id_keying_and_competing_identities(self):
        c = p168.classify_instruments(self.root)
        i = p168.build_identity(self.root, c)
        self.assertEqual(i["stable_key"], "nepse_security_id")
        ids = {x["security_id"] for x in i["identities"]}
        self.assertEqual(ids, {"1", "777"})
        # same company name under two ids -> competing group preserved
        e = json.loads((self.root / "evidence"
                        / "p167_security_master_extract.json")
                       .read_text())
        e["records"].append({
            "symbol": "NABIL2", "in_canonical_master": False,
            "master_isin": "", "master_active_status": "",
            "fields": {"security_id": "999",
                       "active_status": "A",
                       "company_name": "Nabil Bank Limited",
                       "security_name": "Nabil Bank"},
            "sources": ["nepse_security_list"]})
        (self.root / "evidence"
         / "p167_security_master_extract.json").write_text(json.dumps(e))
        c = p168.classify_instruments(self.root)
        i = p168.build_identity(self.root, c)
        self.assertTrue(i["competing_company_name_groups"])

    def test_symbol_multi_id_flagged(self):
        e = json.loads((self.root / "evidence"
                        / "p167_security_master_extract.json")
                       .read_text())
        # same symbol under a second security_id
        e["records"].append({
            "symbol": "NABIL", "in_canonical_master": False,
            "master_isin": "", "master_active_status": "",
            "fields": {"security_id": "555", "active_status": "D",
                       "company_name": "Other Bank Limited"},
            "sources": ["nepse_security_list"]})
        (self.root / "evidence"
         / "p167_security_master_extract.json").write_text(json.dumps(e))
        c = p168.classify_instruments(self.root)
        i = p168.build_identity(self.root, c)
        self.assertIn("NABIL", i["competing_symbol_identities"])


class LifecycleTests(Fixture):
    def test_no_eligibility_inference_from_status(self):
        c = p168.classify_instruments(self.root)
        i = p168.build_identity(self.root, c)
        l = p168.build_lifecycle(self.root, i, c)
        by = {r["symbol"]: r for r in l["records"]}
        self.assertEqual(by["NABIL"]["lifecycle_state_candidate"],
                         "eligible_trading_candidate")
        self.assertFalse(by["NABIL"]
                         ["eligibility_inferred_from_current_status"])
        self.assertEqual(by["DELISTEDCO"]["lifecycle_state_candidate"],
                         "delisted_candidate")
        # delisted has no dates -> they stay null, never fabricated
        self.assertIsNone(by["DELISTEDCO"]["listing_date"])
        self.assertIsNone(by["DELISTEDCO"]["trading_start_date"])


class IntegrityTests(Fixture):
    def test_missing_and_mismatched_captures_detected(self):
        # no manifest in fixture -> verify_integrity should fail safe
        rep = p168.verify_integrity(self.root)
        # manifest absent -> json load raises; wrap expectation
        self.assertFalse(rep.get("integrity_ok", True))

    def test_tampered_capture_fails(self):
        import hashlib
        raw = (self.root / "evidence"
               / "p167_security_master_acquisition" / "raw")
        (raw / "fetch_manifest.json").write_text(json.dumps({
            "captures": [{"path": "evidence/p167_security_master_"
                                  "acquisition/raw/nepse/x.json",
                          "bytes": 4, "sha256": hashlib.sha256(
                              b"good").hexdigest()}]}))
        (raw / "nepse" / "x.json").write_bytes(b"evil")
        rep = p168.verify_integrity(self.root)
        self.assertFalse(rep["integrity_ok"])
        self.assertEqual(rep["p167_mismatched"],
                         ["evidence/p167_security_master_acquisition/"
                          "raw/nepse/x.json"])


class Agent1CoverageTests(Fixture):
    def test_unresolved_pair_mapping(self):
        c = p168.classify_instruments(self.root)
        i = p168.build_identity(self.root, c)
        p315 = self.tmp / "p315.json"
        p315.write_text(json.dumps({"candidates": [
            {"symbol": "NABIL", "status": "UNRESOLVED"},
            {"symbol": "GHOST", "status": "UNRESOLVED"}]}))
        cov = p168.agent1_coverage(self.root, p315, i)
        self.assertEqual(cov["pairs_covered_by_symbol_identity"], 1)
        self.assertEqual(cov["symbols_without_identity"][0]["symbol"],
                         "GHOST")


if __name__ == "__main__":
    unittest.main()
