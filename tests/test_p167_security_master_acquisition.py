#!/usr/bin/env python3
"""P167 tests — security-master acquisition extraction/coverage."""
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


p167 = _load("p167_acq",
             ROOT / "tools" / "p167_security_master_acquisition.py")

MASTER_FIELDS = ["security_id", "symbol", "isin", "instrument_type",
                 "permitted_to_trade", "active_status",
                 "classification_trading_start_date",
                 "lifecycle_valid_from", "lifecycle_valid_to",
                 "lifecycle_evidence_status", "lifecycle_evidence_uri",
                 "first_executed_trade_date", "lifecycle_event_count"]


class ExtractFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        ev = self.tmp / "evidence"
        (ev / "pr469_baseline").mkdir(parents=True)
        raw = ev / "p167_security_master_acquisition" / "raw"
        (raw / "nepse").mkdir(parents=True)
        (raw / "cdsc").mkdir(parents=True)
        # canonical master: one active symbol
        with open(ev / "security_identity_lifecycle_master_"
                  "2026-11-29.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=MASTER_FIELDS)
            w.writeheader()
            w.writerow({"security_id": "1", "symbol": "NABIL",
                        "isin": "NPE001A0000R", "instrument_type":
                        "equity", "permitted_to_trade": "Y",
                        "active_status": "A",
                        "classification_trading_start_date": "",
                        "lifecycle_valid_from": "",
                        "lifecycle_valid_to": "",
                        "lifecycle_evidence_status": "",
                        "lifecycle_evidence_uri": "",
                        "first_executed_trade_date": "",
                        "lifecycle_event_count": "0"})
        (ev / "pr469_baseline" /
         "nepse_security_classification_parsed-classification.json"
         ).write_text(json.dumps([{"symbol": "NABIL",
                                   "isin": "NPE001A0000R",
                                   "listingDate": "1985-11-24",
                                   "tradingStartDate":
                                   "2007-07-25T00:00:00",
                                   "instrumentType": {"code": "EQ"},
                                   "permittedToTrade": "Y",
                                   "id": "1"}]))
        # NEPSE security list: active + delisted + suspended
        (raw / "nepse" / "security_all.json").write_text(json.dumps([
            {"id": 1, "symbol": "NABIL", "securityName": "Nabil Bank",
             "name": "(NABIL) Nabil Bank", "activeStatus": "A"},
            {"id": 216, "symbol": "ACEDBL",
             "securityName": "Ace Development Bank Ltd.",
             "name": "(ACEDBL) Ace Dev Bank", "activeStatus": "D"},
            {"id": 999, "symbol": "SUSPND",
             "securityName": "Suspended Corp", "name": "x",
             "activeStatus": "S"}]))
        # detail for the delisted one
        (raw / "nepse" / "security_detail_216.json").write_text(
            json.dumps({"securityData": {
                "id": 216, "symbol": "ACEDBL",
                "securityName": "Ace Development Bank Ltd.",
                "activeStatus": "D", "permittedToTrade": "N",
                "sector": "Development Banks", "email": "a@b.c"}}))
        # company list
        (raw / "nepse" / "company_list.json").write_text(json.dumps([
            {"id": 1, "companyName": "Nabil Bank Limited",
             "symbol": "NABIL", "status": "A",
             "sectorName": "Commercial Banks",
             "regulatoryBody": "Nepal Rastra Bank",
             "instrumentType": "Equity"},
            {"id": 216, "companyName": "Ace Development Bank",
             "symbol": "ACEDBL", "status": "D",
             "sectorName": "Development Banks",
             "regulatoryBody": "Nepal Rastra Bank",
             "instrumentType": "Equity"}]))
        # classification page
        (raw / "nepse" / "classification_page_000.json").write_text(
            json.dumps({"content": [{"symbol": "NABIL",
                                     "isin": "NPE001A0000R",
                                     "listingDate": "1985-11-24",
                                     "tradingStartDate":
                                     "2007-07-25T00:00:00",
                                     "instrumentType": {"code": "EQ"},
                                     "permittedToTrade": "Y",
                                     "id": "1"}],
                        "totalPages": 1}))
        # CDSC isinscrip page with header + 2 rows
        (raw / "cdsc" / "isinscrip_page_001.html").write_text(
            "<html><body><table><tr><th>S.N</th><th>DESCRIPTION</th>"
            "<th>SCRIP</th><th>ISIN</th><th>ISIN TYPE</th>"
            "<th>ISSUED CAPITAL</th><th>LISTED CAPITAL</th>"
            "<th>RTA NAME</th></tr>"
            "<tr><td>1</td><td>ACE DEV BANK - ORDINARY SHARE</td>"
            "<td>ACEDBL</td><td>NPE216A00001</td><td>ORDINARY SHARE</td>"
            "<td>100</td><td>100</td><td>RTA X</td></tr>"
            "<tr><td>2</td><td>NABIL BANK - ORDINARY SHARE</td>"
            "<td>NABIL</td><td>NPE001A0000R</td><td>ORDINARY SHARE</td>"
            "<td>200</td><td>200</td><td>RTA Y</td></tr>"
            "</table></body></html>")
        self.root = self.tmp

    def test_extract_universe_and_isin(self):
        e = p167.build_extract(self.root)
        self.assertEqual(e["symbols_total"], 3)
        self.assertEqual(e["symbols_in_master"], 1)
        self.assertEqual(e["symbols_new_vs_master"], 2)
        by = {r["symbol"]: r for r in e["records"]}
        self.assertEqual(by["ACEDBL"]["fields"]["isin"], "NPE216A00001")
        self.assertEqual(by["ACEDBL"]["fields"]["active_status"], "D")
        self.assertEqual(by["ACEDBL"]["fields"]["sector"],
                         "Development Banks")
        self.assertEqual(by["SUSPND"]["fields"]["active_status"], "S")
        # NABIL ISIN agrees across classification + CDSC + master
        self.assertEqual(e["isin_conflicts_vs_master"], [])

    def test_extract_detects_isin_conflict(self):
        # corrupt CDSC ISIN for NABIL -> conflict vs master recorded
        p = (self.root / "evidence/p167_security_master_acquisition"
             / "raw/cdsc/isinscrip_page_001.html")
        p.write_text(p.read_text().replace("NPE001A0000R</td><td>ORDINARY",
                                           "NPE999Z99999</td><td>ORDINARY"))
        e = p167.build_extract(self.root)
        self.assertEqual(len(e["isin_conflicts_vs_master"]), 1)
        self.assertEqual(e["isin_conflicts_vs_master"][0]["symbol"],
                         "NABIL")

    def test_coverage_counts(self):
        e = p167.build_extract(self.root)
        c = p167.build_coverage(self.root, e)
        self.assertEqual(c["canonical_master_records"], 1)
        self.assertEqual(c["acquired_universe_records"], 3)
        self.assertEqual(c["new_records_vs_master"], 2)
        self.assertEqual(c["new_records_with_isin"], 1)  # ACEDBL only
        self.assertEqual(c["by_active_status"]["D"]["total"], 1)
        self.assertEqual(c["isin_coverage"]["cdsc_isinscrip_symbols"], 2)

    def test_deterministic(self):
        a = p167.build_extract(self.root)
        b = p167.build_extract(self.root)
        strip = lambda d: {k: v for k, v in d.items()
                           if k != "generated_at"}
        self.assertEqual(strip(a), strip(b))


class TableParserTests(unittest.TestCase):
    def test_table_extraction(self):
        p = p167._TableParser()
        p.feed("<html><body><p>noise</p><table>"
               "<tr><td>a</td><td>b</td></tr>"
               "<tr><td>c</td><td>d</td></tr></table>"
               "<table><tr><td>ignored</td></tr></table></body></html>")
        self.assertEqual(p.rows, [["a", "b"], ["c", "d"]])


if __name__ == "__main__":
    unittest.main()
