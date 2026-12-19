#!/usr/bin/env python3
"""Regression tests for tools/p266_phase2_adjudication.py.

Synthetic fixtures only — adjudication logic is exercised directly
without touching the committed evidence files.
"""
import csv
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p266_phase2_adjudication as m  # noqa: E402


def _inv(**kw):
    base = {"gap_id": "P266-OHV-2015-01-01-TEST", "category":
            "OHLCV_RECONCILIATION_CONFLICT", "trade_date": "2015-01-01",
            "symbol": "TEST", "owner": "devin",
            "validation_status": "CONFLICT_REVIEW",
            "evidence_refs": "p240", "admitted_records": "0"}
    base.update(kw)
    return base


class TestOhlcvAdjudication(unittest.TestCase):
    def setUp(self):
        self.recon = {("2015-01-01", "TEST"): {
            "open": Decimal("100"), "high": Decimal("110"),
            "low": Decimal("95"), "close": Decimal("105"),
            "volume": Decimal("1000"), "turnover": Decimal("105000"),
            "txn_count": "10"}}
        self.verified = {("TEST", "2015-01-01"): {
            "open": Decimal("100"), "high": Decimal("110"),
            "low": Decimal("95"), "close": Decimal("105"),
            "volume": Decimal("1000")}}
        self.vsym = {"TEST": ["2014-12-31", "2015-01-01"]}
        self.verified[("TEST", "2014-12-31")] = {
            "open": Decimal("90"), "high": Decimal("95"),
            "low": Decimal("88"), "close": Decimal("95"),
            "volume": Decimal("500")}

    def test_exact_match_reconciled(self):
        v, d = m.adjudicate_ohlcv(_inv(), self.recon, self.verified,
                                  self.vsym)
        self.assertEqual(v, "RECONCILED_EXACT")

    def test_open_carry_artifact_resolved(self):
        # official open == prev verified close (carry), recon open =
        # true first trade -> semantic resolution
        self.verified[("TEST", "2015-01-01")]["open"] = Decimal("95")
        self.recon[("2015-01-01", "TEST")]["open"] = Decimal("100")
        v, d = m.adjudicate_ohlcv(_inv(), self.recon, self.verified,
                                  self.vsym)
        self.assertEqual(v, "RESOLVED_SEMANTIC_DIFFERENCE")
        self.assertIn("carry artifact", d)

    def test_open_unverifiable_needs_review(self):
        # official open differs from both recon open and prev close
        self.verified[("TEST", "2015-01-01")]["open"] = Decimal("97")
        self.recon[("2015-01-01", "TEST")]["open"] = Decimal("100")
        v, d = m.adjudicate_ohlcv(_inv(), self.recon, self.verified,
                                  self.vsym)
        self.assertEqual(v, "NEEDS_REVIEW")

    def test_close_semantics_resolved(self):
        # recon close (last trade) inside official range but != official
        # settlement close -> semantic difference
        self.recon[("2015-01-01", "TEST")]["close"] = Decimal("108")
        self.verified[("TEST", "2015-01-01")]["close"] = Decimal("105")
        v, d = m.adjudicate_ohlcv(_inv(), self.recon, self.verified,
                                  self.vsym)
        self.assertEqual(v, "RESOLVED_SEMANTIC_DIFFERENCE")
        self.assertIn("semantic", d)

    def test_volume_mismatch_needs_review(self):
        self.recon[("2015-01-01", "TEST")]["volume"] = Decimal("1200")
        v, d = m.adjudicate_ohlcv(_inv(), self.recon, self.verified,
                                  self.vsym)
        self.assertEqual(v, "NEEDS_REVIEW")

    def test_missing_evidence(self):
        v, d = m.adjudicate_ohlcv(_inv(symbol="GHOST"), self.recon,
                                  self.verified, self.vsym)
        self.assertEqual(v, "EVIDENCE_MISSING")


class TestPresenceAdjudication(unittest.TestCase):
    def test_floorsheet_present(self):
        recon = {("2015-01-01", "SKBBL"): {
            "open": Decimal("1"), "high": Decimal("1"),
            "low": Decimal("1"), "close": Decimal("1"),
            "volume": Decimal("10"), "turnover": Decimal("10"),
            "txn_count": "3"}}
        v, d = m.adjudicate_presence(
            _inv(category="FLOORSHEET_PRESENCE_GAP", symbol="SKBBL"),
            recon, {})
        self.assertEqual(v, "FLOORSHEET_PRESENT_WITH_TRANSACTIONS")
        self.assertIn("txn_count=3", d)

    def test_no_evidence(self):
        v, d = m.adjudicate_presence(
            _inv(category="FLOORSHEET_PRESENCE_GAP", symbol="SKBBL"),
            {}, {})
        self.assertEqual(v, "NO_EVIDENCE_REMAINS")


class TestContractAdjudication(unittest.TestCase):
    def test_rounding_vs_material(self):
        exc = {("2015-01-01", "123"):
               {"exception": "AMOUNT_ARITHMETIC_MISMATCH",
                "row_number": "5"}}
        v, _ = m.adjudicate_contract(_inv(
            category="CONTRACT_ROW_EXCEPTION",
            gap_id="P266-CON-2015-01-01-123",
            actual_value="amount=100.0 diff=0.4"), exc)
        self.assertEqual(v, "AMOUNT_ROUNDING_EXCEPTION_QUARANTINED")
        v, _ = m.adjudicate_contract(_inv(
            category="CONTRACT_ROW_EXCEPTION",
            gap_id="P266-CON-2015-01-01-124",
            actual_value="amount=100.0 diff=12.5"), exc)
        self.assertEqual(v, "MATERIAL_ARITHMETIC_REVIEW")

    def test_duplicate_quarantined(self):
        v, _ = m.adjudicate_contract(_inv(
            category="CONTRACT_ROW_EXCEPTION",
            gap_id="P266-CON-2016-07-25-999",
            actual_value="CONTRACT_ID_DUPLICATE at row ",
            symbol=""), {})
        self.assertEqual(v, "DUPLICATE_CONTRACT_QUARANTINED")


class TestP267StagingEvidence(unittest.TestCase):
    def test_session_requires_complete_database_and_evidence_readback(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            saved = (m.P267_DB, m.P267_SUMMARY, m.P267_BARS,
                     m.P267_CONTROLS, m.P267_CONFLICTS, m.P267_MISMATCHES)
            m.P267_DB = td / "p267.sqlite"
            m.P267_SUMMARY = td / "summary.json"
            m.P267_BARS = td / "bars.csv"
            m.P267_CONTROLS = td / "controls.csv"
            m.P267_CONFLICTS = td / "conflicts.csv"
            m.P267_MISMATCHES = td / "mismatches.csv"
            try:
                m.P267_BARS.write_text(
                    "trade_date,symbol,open,high,low,close,volume,turnover,prev_close,geometry_class,open_carry_verified,resolution,payloads\\n"
                    "2015-01-01,TEST,100,110,95,105,1000,105000,95,strict,0,unanimous,aa\\n")
                m.P267_CONTROLS.write_text(
                    "trade_date,symbol,txn_count,shares,turnover\\n"
                    "2015-01-01,TEST,10,1000,105000\\n")
                m.P267_CONFLICTS.write_text(
                    "trade_date,symbol,field,values,payloads\\n"
                    "2015-01-01,TEST,close,104|105,aa|bb\\n")
                m.P267_MISMATCHES.write_text(
                    "trade_date,symbol,field,class,bar_value,floorsheet_value\\n"
                    "2015-01-01,TEST,volume,odd_lot_suspect,1001,1000\\n")
                evidence_hashes = {
                    "bars": hashlib.sha256(m.P267_BARS.read_bytes()).hexdigest(),
                    "controls": hashlib.sha256(m.P267_CONTROLS.read_bytes()).hexdigest(),
                    "conflicts": hashlib.sha256(m.P267_CONFLICTS.read_bytes()).hexdigest(),
                    "mismatches": hashlib.sha256(m.P267_MISMATCHES.read_bytes()).hexdigest(),
                }
                summary = {
                    "per_date": {"2015-01-01": {"bars": 1, "controls": 1}},
                    "evidence_sha256": evidence_hashes,
                }
                m.P267_SUMMARY.write_text(json.dumps(summary))
                manifest = {
                    "bars_csv_sha256": evidence_hashes["bars"],
                    "controls_csv_sha256": evidence_hashes["controls"],
                    "conflicts_csv_sha256": evidence_hashes["conflicts"],
                    "mismatches_csv_sha256": evidence_hashes["mismatches"],
                    "summary": summary,
                }
                with closing(sqlite3.connect(str(m.P267_DB))) as con:
                    con.execute("CREATE TABLE release_scope("
                                "admitted INTEGER, production_activation INTEGER, "
                                "source_manifest TEXT)")
                    con.execute("INSERT INTO release_scope VALUES(0,0,?)",
                                (json.dumps(manifest),))
                    con.execute("""CREATE TABLE recovered_bars(
                        trade_date TEXT,symbol TEXT,open TEXT,high TEXT,low TEXT,
                        close TEXT,volume TEXT,turnover TEXT,prev_close TEXT,
                        geometry_class TEXT,open_carry_verified INTEGER,
                        resolution TEXT,payloads TEXT)""")
                    con.execute("INSERT INTO recovered_bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                ("2015-01-01","TEST","100","110","95","105",
                                 "1000","105000","95","strict",0,"unanimous","aa"))
                    con.execute("""CREATE TABLE floorsheet_controls(
                        trade_date TEXT,symbol TEXT,txn_count INTEGER,shares TEXT,turnover TEXT)""")
                    con.execute("INSERT INTO floorsheet_controls VALUES(?,?,?,?,?)",
                                ("2015-01-01","TEST",10,"1000","105000"))
                    con.execute("""CREATE TABLE symbol_conflicts(
                        trade_date TEXT,symbol TEXT,field TEXT,conflict_values TEXT,payloads TEXT)""")
                    con.execute("INSERT INTO symbol_conflicts VALUES(?,?,?,?,?)",
                                ("2015-01-01","TEST","close","104|105","aa|bb"))
                    con.execute("""CREATE TABLE control_mismatches(
                        trade_date TEXT,symbol TEXT,field TEXT,class TEXT,
                        bar_value TEXT,floorsheet_value TEXT)""")
                    con.execute("INSERT INTO control_mismatches VALUES(?,?,?,?,?,?)",
                                ("2015-01-01","TEST","volume","odd_lot_suspect","1001","1000"))
                    con.commit()
                self.assertEqual(m._verified_p267_date_bars("2015-01-01", summary), 1)
                with closing(sqlite3.connect(str(m.P267_DB))) as con:
                    con.execute("UPDATE recovered_bars SET close='999'")
                    con.commit()
                self.assertEqual(m._verified_p267_date_bars("2015-01-01", summary), 0)
                with closing(sqlite3.connect(str(m.P267_DB))) as con:
                    con.execute("UPDATE recovered_bars SET close='105'")
                    con.execute("DELETE FROM floorsheet_controls")
                    con.commit()
                self.assertEqual(m._verified_p267_date_bars("2015-01-01", summary), 0)
            finally:
                (m.P267_DB, m.P267_SUMMARY, m.P267_BARS,
                 m.P267_CONTROLS, m.P267_CONFLICTS,
                 m.P267_MISMATCHES) = saved


class TestStageVerifyRollback(unittest.TestCase):
    def test_stage_verify_and_rollback(self):
        row = {"gap_id": "P266-OHV-2015-01-01-TEST",
               "category": "OHLCV_RECONCILIATION_CONFLICT",
               "trade_date": "2015-01-01", "symbol": "TEST",
               "owner": "devin", "validation_status": "CONFLICT_REVIEW",
               "proposed_status": "RESOLVED_SEMANTIC_DIFFERENCE",
               "adjudication_detail": "open carry artifact",
               "evidence_refs": "p240", "admitted_records": "0"}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            saved_csv, saved_json = m.OUT_CSV, m.OUT_JSON
            m.OUT_CSV = td / m.OUT_CSV.name
            m.OUT_JSON = td / m.OUT_JSON.name
            try:
                with m.OUT_CSV.open("w", newline="") as fh:
                    w = csv.DictWriter(fh, fieldnames=list(row))
                    w.writeheader()
                    w.writerow(row)
                m.OUT_JSON.write_text(json.dumps({"x": 1}))
                db = td / "adj.sqlite"
                import argparse
                self.assertEqual(m.cmd_stage(
                    argparse.Namespace(db=str(db))), 0)
                self.assertEqual(m.cmd_verify(
                    argparse.Namespace(db=str(db))), 0)
                with closing(sqlite3.connect(str(db))) as con:
                    scope = con.execute(
                        "SELECT admitted, production_activation "
                        "FROM release_scope").fetchall()
                self.assertEqual(scope, [(0, 0)])
                db.unlink()
                self.assertFalse(db.exists())
            finally:
                m.OUT_CSV, m.OUT_JSON = saved_csv, saved_json


if __name__ == "__main__":
    unittest.main()
