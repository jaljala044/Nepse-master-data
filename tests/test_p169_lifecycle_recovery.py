#!/usr/bin/env python3
"""P169 tests — register, predecessors, notices, resolver, requests."""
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


p169 = _load("p169_lr",
             ROOT / "tools" / "p169_lifecycle_recovery.py")

MASTER_FIELDS = ["security_id", "symbol", "isin", "instrument_type",
                 "permitted_to_trade", "active_status",
                 "classification_trading_start_date",
                 "lifecycle_valid_from", "lifecycle_valid_to",
                 "lifecycle_evidence_status", "lifecycle_evidence_uri",
                 "first_executed_trade_date", "lifecycle_event_count"]


def _mkroot(tmp: Path):
    ev = tmp / "evidence"
    for d in ("p167_security_master_acquisition/raw/nepse",
              "p167_security_master_acquisition/raw/cdsc",
              "pr469_baseline", "p213_reconstructed_ohlcv_v2"):
        (ev / d).mkdir(parents=True, exist_ok=True)
    with open(ev / "security_identity_lifecycle_master_"
              "2026-11-29.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MASTER_FIELDS)
        w.writeheader()
    (ev / "pr469_baseline" /
     "nepse_security_classification_parsed-classification.json"
     ).write_text("[]")
    (ev / "pr469_baseline" /
     "nepse_security_lifecycle_events_2026-11-26.csv").write_text(
        "event_id,security_id,symbol,event_type,event_date,"
        "evidence_tier,source_url,source_label,review_status,notes\n")
    return tmp


def _write_extract(tmp: Path, records):
    (tmp / "evidence" / "p167_security_master_extract.json"
     ).write_text(json.dumps({"records": records}))


def _rec(sym, sid, status="A", isin=None, sources=None):
    return {"symbol": sym, "in_canonical_master": False,
            "master_isin": "", "master_active_status": "",
            "fields": {"security_id": sid, "active_status": status,
                       "isin": isin, "security_name": sym + " Ltd",
                       "company_name": sym + " Limited"},
            "sources": sources or ["nepse_security_list"]}


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.root = _mkroot(self.tmp)
        ev = self.root / "evidence"
        _write_extract(self.root, [
            _rec("NABIL", "1", isin="NPE001A0000R",
                 sources=["nepse_classification"]),
            _rec("NIMB", "132"),
            _rec("DELISTEDCO", "777", status="D"),
        ])
        (ev / "p168_security_identities.json").write_text(json.dumps({
            "identities": [
                {"security_id": "1", "canonical_symbol": "NABIL",
                 "all_symbols": ["NABIL"], "isin": "NPE001A0000R",
                 "instrument_class": "ordinary_equity",
                 "identity_evidence": {"listing_date": "1985-11-24",
                                       "trading_start_date":
                                       "2007-07-25"},
                 "ticker_reuse_risk": False},
                {"security_id": "132", "canonical_symbol": "NIMB",
                 "all_symbols": ["NIMB"], "isin": None,
                 "instrument_class": "ordinary_equity",
                 "identity_evidence": {"listing_date": None,
                                       "trading_start_date":
                                       "2023-02-23"},
                 "ticker_reuse_risk": True,
                 "notes": ["P137 boundary"]},
                {"security_id": "777", "canonical_symbol": "DELISTEDCO",
                 "all_symbols": ["DELISTEDCO"], "isin": None,
                 "instrument_class": "ordinary_equity",
                 "identity_evidence": {},
                 "ticker_reuse_risk": False},
            ]}))
        (ev / "p168_lifecycle_universe.json").write_text(json.dumps({
            "records": [
                {"symbol": "NABIL", "listing_date": "1985-11-24",
                 "trading_start_date": "2007-07-25",
                 "lifecycle_state_candidate": "eligible_trading_"
                 "candidate", "active_status": "A", "sector": "Banks"},
                {"symbol": "NIMB", "listing_date": None,
                 "trading_start_date": "2023-02-23",
                 "lifecycle_state_candidate": "eligible_trading_"
                 "candidate", "active_status": "A", "sector": None},
                {"symbol": "DELISTEDCO", "listing_date": None,
                 "trading_start_date": None,
                 "lifecycle_state_candidate": "delisted_candidate",
                 "active_status": "D", "sector": "Hotels"},
            ]}))

    def test_resolved(self):
        r = p169.resolve_identity(self.root, symbol="NABIL")
        self.assertEqual(r["decision"], "RESOLVED")
        self.assertEqual(r["security_id"], "1")

    def test_nimb_pre_boundary_rejected(self):
        r = p169.resolve_identity(self.root, symbol="NIMB",
                                  trade_date="2020-01-01")
        self.assertEqual(r["decision"], "PREDECESSOR_UNRESOLVED")
        r2 = p169.resolve_identity(self.root, symbol="NIMB",
                                   trade_date="2024-01-01")
        self.assertEqual(r2["decision"], "RESOLVED")
        self.assertEqual(r2["security_id"], "132")

    def test_pre_listing_rejected(self):
        r = p169.resolve_identity(self.root, symbol="NABIL",
                                  trade_date="1990-01-01")
        self.assertEqual(r["decision"], "PRE_LISTING_OBSERVATION")

    def test_unknown_and_ambiguous(self):
        r = p169.resolve_identity(self.root, symbol="GHOST")
        self.assertEqual(r["decision"], "UNKNOWN_SYMBOL")
        r2 = p169.resolve_identity(self.root, security_id="999")
        self.assertEqual(r2["decision"], "UNRESOLVED")
        self.assertIn("unknown_security_id", r2["errors"])

    def test_symbol_sid_mismatch(self):
        r = p169.resolve_identity(self.root, symbol="NABIL",
                                  security_id="132")
        self.assertIn("symbol_security_id_mismatch", r["errors"])


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        self.root = _mkroot(self.tmp)
        self.p315 = self.tmp / "p315"
        self.p315.mkdir()
        # two pinned-year shards with unresolved candidates
        for year in ("2018", "2020"):
            (self.p315 / f"p315_recovery_candidates_{year}_"
             "2026-12-01.json").write_text(json.dumps({
                "candidates": [
                    {"symbol": "NIB", "security_id": "",
                     "record_status": "UNRESOLVED",
                     "trade_date": "2020-01-02"},
                    {"symbol": "GHOST", "security_id": "55",
                     "record_status": "UNRESOLVED",
                     "trade_date": "2020-01-03"},
                    {"symbol": "OKSYM", "security_id": "1",
                     "record_status": "RECOVERY_CANDIDATE",
                     "trade_date": "2020-01-04"},
                ]}))
        _write_extract(self.root, [
            _rec("NIB", ""), _rec("OKSYM", "1")])

    def test_register_reconciliation(self):
        reg = p169.build_missing_identity_register(self.root,
                                                   self.p315)
        self.assertEqual(reg["unresolved_symbols_total"], 2)
        self.assertEqual(reg["unresolved_pairs_total"], 4)
        miss = {r["symbol"]: r for r in
                reg["missing_identity_records"]}
        # NIB is in the P167 universe -> covered by symbol;
        # GHOST absent -> missing identity record
        self.assertNotIn("NIB", miss)
        self.assertIn("GHOST", miss)
        # OKSYM is RECOVERY_CANDIDATE -> not counted
        self.assertEqual(reg["missing_identity_count"], 1)
        self.assertEqual(reg["covered_by_symbol_identity"], 1)

    def test_missing_shards_flagged(self):
        reg = p169.build_missing_identity_register(self.root,
                                                   self.p315)
        self.assertEqual(reg["source_artifacts"]["2018"]["status"]
                         if "status" in reg["source_artifacts"]["2018"]
                         else "present", "present")
        self.assertEqual(reg["source_artifacts"]["2024"].get(
            "status"), "MISSING")


class NoticeExtractTests(unittest.TestCase):
    def test_quality_classification(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            tmp, ignore_errors=True))
        root = _mkroot(tmp)
        pdfdir = (root / "evidence/p168_incremental/raw/"
                  "nepse_notice_pdfs")
        pdfdir.mkdir(parents=True)
        (root / "evidence/p168_incremental/raw/"
         "nepse_notice_pdfs_manifest.json").write_text(json.dumps(
            {"captures": []}))
        # fake pdf -> unparseable path
        (pdfdir / "bad.pdf").write_bytes(b"not a pdf")
        (pdfdir / "img.jpg").write_bytes(b"\xff\xd8\xff")
        out = p169.extract_notice_events(root)
        q = {d["file"]: d["quality"] for d in out["documents"]}
        self.assertIn("img.jpg", q)
        self.assertEqual(q["img.jpg"], "image_only_not_text_extracted")
        self.assertEqual(out["confirmed_lifecycle_events"], 0)


class ReclassifyTests(unittest.TestCase):
    def test_security_name_resolution(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            tmp, ignore_errors=True))
        root = _mkroot(tmp)
        ev = root / "evidence"
        (ev / "p168_instrument_classification.json").write_text(
            json.dumps({"records": [
                {"symbol": "FOOPO", "instrument_class": "unclassified",
                 "security_id": "1", "active_status": "D",
                 "class_basis": ["no_authoritative_instrument_"
                                 "metadata"], "isin": None,
                 "in_canonical_master": False,
                 "authoritative_votes": 0},
                {"symbol": "BAR", "instrument_class":
                 "ordinary_equity", "security_id": "2",
                 "active_status": "A", "isin": "X",
                 "in_canonical_master": True,
                 "authoritative_votes": 3},
            ]}))
        det = ev / "p169_incremental/raw/nepse_details"
        det.mkdir(parents=True)
        (det / "security_detail_1.json").write_text(json.dumps(
            {"securityData": {"symbol": "FOOPO",
                              "securityName": "Foo Limited Promoter "
                              "Share"}}))
        (ev / "p169_incremental/raw/nepse_details_manifest.json"
         ).write_text(json.dumps({"captures": [
            {"file": "evidence/p169_incremental/raw/nepse_details/"
                     "security_detail_1.json", "symbol": "FOOPO",
             "security_id": "1"}]}))
        out = p169.reclassify_instruments(root)
        self.assertEqual(out["newly_classified"], 1)
        by = {r["symbol"]: r for r in out["records"]}
        self.assertEqual(by["FOOPO"]["instrument_class"],
                         "promoter_share")
        self.assertEqual(by["BAR"]["instrument_class"],
                         "ordinary_equity")


class RequestsTests(unittest.TestCase):
    def test_p165_schema_and_integrity(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            tmp, ignore_errors=True))
        root = _mkroot(tmp)
        ev = root / "evidence"
        _write_extract(root, [
            {"symbol": "FOO", "in_canonical_master": False,
             "master_isin": "", "master_active_status": "",
             "fields": {"security_id": "9", "isin":
                        "NPE322A00005"},
             "sources": ["nepse_security_list"]}])
        (ev / "p168_admission_requests.json").write_text(json.dumps({
            "requests": [{
                "request_id": "p168-abc",
                "record_key": {"symbol": "FOO", "security_id": "9",
                               "field": "security_identity"},
                "proposed_value": {"isin": "NPE322A00005",
                                   "active_status": "A"},
            }]}))
        (ev / "p168_instrument_classification.json").write_text(
            json.dumps({"records": [
                {"symbol": "FOO", "instrument_class":
                 "ordinary_equity", "security_id": "9",
                 "active_status": "A", "isin": "NPE322A00005",
                 "in_canonical_master": False}]}))
        out = p169.build_p165_compatible_requests(root, {
            "records": json.loads(
                (ev / "p168_instrument_classification.json")
                .read_text())["records"]})
        self.assertEqual(out["requests_total"], 1)
        r = out["requests"][0]
        self.assertEqual(r["status"], "PENDING_INDEPENDENT_REVIEW")
        self.assertEqual(r["kind"],
                         "identity_lifecycle_admission_request")
        self.assertTrue(r["evidence_sha256"])
        # strip internal field before integrity check semantics
        p165 = p169._p165()
        pub = {k: v for k, v in r.items() if not k.startswith("_")}
        self.assertEqual(p165.verify_request_integrity(pub), [])


if __name__ == "__main__":
    unittest.main()
