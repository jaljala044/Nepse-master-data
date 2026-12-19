#!/usr/bin/env python3
"""Regression tests for tools/p267_recovered_session_staging.py.

All fixtures are synthetic — CI has no access to the private staging
archives. Covers Decimal parsing, per-source bar extraction, payload
dedup/conflict detection, floorsheet control aggregation, SQLite
stage/read-back/rollback, and the admitted=0 release gate.
"""
import csv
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
import p267_recovered_session_staging as m  # noqa: E402


def _write_csv(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


class TestDecimalAndGeometry(unittest.TestCase):
    def test_dec_normalizes_separators_and_rejects_bad(self):
        self.assertEqual(m._dec("1,234.50"), Decimal("1234.50"))
        self.assertEqual(m._dec("474"), Decimal("474"))
        self.assertIsNone(m._dec(""))
        self.assertIsNone(m._dec("abc"))
        self.assertIsNone(m._dec(None))

    def test_extract_bars_per_symbol_csv(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ADBL.csv"
            _write_csv(p, ["published_date", "open", "high", "low",
                           "close", "per_change", "traded_quantity",
                           "traded_amount", "status"],
                       [["2015-01-01", "1", "2", "1", "2", "0", "5",
                         "10", "0"],
                        ["2015-02-18", "474", "480", "470", "476",
                         "0", "1030", "363590", "0"]])
            bars, err = m.extract_bars(p, "aabishkar2", "2015-02-18")
            self.assertEqual(err, "")
            self.assertEqual(bars["ADBL"]["close"], Decimal("476"))
            self.assertEqual(bars["ADBL"]["volume"], Decimal("1030"))

    def test_extract_bars_rejects_adjusted_series(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ADBL_adjusted.csv"
            _write_csv(p, ["time", "symbol", "open", "close", "high",
                           "low", "volume", "category"],
                       [["2015-02-18", "ADBL", "1", "2", "2", "1",
                         "5", "stock"]])
            bars, err = m.extract_bars(p, "menace", "2015-02-18")
            self.assertEqual(bars, {})
            self.assertEqual(err, "adjusted_series")

    def test_scanner_digest_is_bound_to_parsed_bytes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ADBL.csv"
            raw = b"date,open,high,low,close\n2015-02-18,1,2,1,2\n"
            p.write_bytes(raw)
            with m._open_text(p, hashlib.sha256(raw).hexdigest()) as fh:
                self.assertIn("2015-02-18", fh.read())
            with self.assertRaises(ValueError):
                m._open_text(p, "0" * 64)

    def test_compressed_symbol_and_date_normalization(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ADBL.csv.gz"
            self.assertEqual(m._symbol_from_name(p, "aabishkar2"), "ADBL")
        self.assertEqual(m._normalize_date("18/02/2015"), "2015-02-18")
        self.assertEqual(m._normalize_date("2015-02-18T00:00:00"), "2015-02-18")

    def test_extract_bars_menace_unadjusted_column_names(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ADBL_unadjusted.csv"
            _write_csv(p, ["time", "symbol", "open", "close", "high",
                           "low", "volume", "category"],
                       [["2015-02-18", "ADBL", "474", "476", "480",
                         "470", "1030", "stock"]])
            bars, err = m.extract_bars(p, "menace", "2015-02-18")
            self.assertEqual(err, "")
            # menace order is open,close,high,low — DictReader by name
            self.assertEqual(bars["ADBL"]["high"], Decimal("480"))
            self.assertEqual(bars["ADBL"]["low"], Decimal("470"))

    def test_extract_floorsheet_totals(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2015_02_18_floorsheet.csv"
            _write_csv(p, ["#", "Transact. No.", "Symbol", "Buyer",
                           "Seller", "Quantity", "Rate", "Amount",
                           "Date"],
                       [["1", "201502182491681", "ADBL", "5", "1",
                         "30", "474.0", "14220.0", "2015-02-18"],
                        ["2", "201502182491825", "ADBL", "9", "2",
                         "70", "476.0", "33320.0", "2015-02-18"],
                        ["3", "201502182491826", "AHPC", "1", "2",
                         "10", "300.0", "3000.0", "2015-02-18"],
                        ["4", "201502182491827", "ADBL", "1", "1",
                         "5", "1.0", "5.0", "2015-02-19"]])
            totals, err = m.extract_floorsheet_totals(p, "2015-02-18")
            self.assertEqual(err, "")
            # 2015-02-19 row excluded by date filter
            self.assertEqual(totals["ADBL"],
                             (2, Decimal("100"), Decimal("47540")))
            self.assertEqual(totals["AHPC"],
                             (1, Decimal("10"), Decimal("3000")))


    def test_resolved_symlink_keeps_original_symbol_filename(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "payload.csv"
            _write_csv(p, ["date", "open", "high", "low", "close", "volume"],
                       [["2015-02-18", "1", "2", "1", "2", "5"]])
            bars, err = m.extract_bars(
                p, "aabishkar2", "2015-02-18", source_name="ADBL.csv")
            self.assertEqual(err, "")
            self.assertIn("ADBL", bars)
            self.assertNotIn("payload", bars)

    def test_stage_hashes_the_exact_bytes_it_parses(self):
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bars.csv"
            raw = b"trade_date,symbol,close\\n2015-02-18,ADBL,10\\n"
            p.write_bytes(raw)
            rows, digest = m._read_csv_snapshot(p)
            p.write_bytes(b"trade_date,symbol,close\\n2015-02-18,ADBL,99\\n")
            self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
            self.assertEqual(rows[0]["close"], "10")

    def test_scanner_date_formats_and_ambiguous_locale_dates(self):
        self.assertEqual(m._normalize_date("02/18/2015"), "2015-02-18")
        self.assertEqual(m._normalize_date("2015.02.18"), "2015-02-18")
        self.assertEqual(m._normalize_date("18_02_2015"), "2015-02-18")
        self.assertEqual(m._normalize_date("02_18_2015"), "2015-02-18")
        self.assertEqual(m._normalize_date("06/12/2015"), "")

    def test_floorsheet_date_column_d_is_supported(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d_column.csv"
            _write_csv(p, ["symbol", "quantity", "amount", "d"],
                       [["ADBL", "5", "50", "2015-02-18"]])
            totals, err = m.extract_floorsheet_totals(p, "2015-02-18")
            self.assertEqual(err, "")
            self.assertEqual(totals["ADBL"], (1, Decimal("5"), Decimal("50")))


class TestStageVerifyRollback(unittest.TestCase):
    def _fixture_csvs(self, td: Path):
        bars = [{"trade_date": "2015-02-18", "symbol": "ADBL",
                 "resolution": "unanimous",
                 "open": "479", "high": "479", "low": "472",
                 "close": "474", "volume": "100", "turnover": "47540",
                 "prev_close": "479", "geometry_class": "strict",
                 "open_carry_verified": "0", "payloads": "aa|bb"}]
        controls = [{"trade_date": "2015-02-18", "symbol": "ADBL",
                     "txn_count": "2", "shares": "100",
                     "turnover": "47540"}]
        for name, fields, rows in (
                (m.BARS_CSV.name, list(bars[0]), bars),
                (m.CONTROLS_CSV.name,
                 ["trade_date", "symbol", "txn_count", "shares",
                  "turnover"], controls),
                (m.CONFLICTS_CSV.name,
                 ["trade_date", "symbol", "field", "values",
                  "payloads"],
                 [{"trade_date": "2015-02-18", "symbol": "ADBL",
                   "field": "close", "values": "473|474",
                   "payloads": "aa|bb"}]),
                (m.MISMATCH_CSV.name,
                 ["trade_date", "symbol", "field", "class",
                  "bar_value", "floorsheet_value"],
                 [{"trade_date": "2015-02-18", "symbol": "ADBL",
                   "field": "volume", "class": "odd_lot_suspect",
                   "bar_value": "101", "floorsheet_value": "100"}])):
            with (td / name).open("w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
        evidence_hashes = {
            "bars": m._sha256_file(td / m.BARS_CSV.name),
            "controls": m._sha256_file(td / m.CONTROLS_CSV.name),
            "conflicts": m._sha256_file(td / m.CONFLICTS_CSV.name),
            "mismatches": m._sha256_file(td / m.MISMATCH_CSV.name),
        }
        (td / m.SUMMARY_JSON.name).write_text(json.dumps({
            "bars_accepted": 1, "floorsheet_controls": 1,
            "evidence_sha256": evidence_hashes}))

    def test_stage_verify_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            saved = (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                     m.MISMATCH_CSV, m.SUMMARY_JSON)
            m.BARS_CSV, m.CONTROLS_CSV = td / m.BARS_CSV.name, \
                td / m.CONTROLS_CSV.name
            m.CONFLICTS_CSV, m.MISMATCH_CSV = \
                td / m.CONFLICTS_CSV.name, td / m.MISMATCH_CSV.name
            m.SUMMARY_JSON = td / m.SUMMARY_JSON.name
            try:
                self._fixture_csvs(td)
                db = td / "staging.sqlite"
                building_sentinel = db.with_name(db.name + ".building")
                building_sentinel.write_text("another invocation owns this file")
                self.assertEqual(m.cmd_stage(
                    argparse_ns(db=str(db))), 0)
                self.assertTrue(db.is_file())
                self.assertEqual(building_sentinel.read_text(),
                                 "another invocation owns this file")
                self.assertEqual(m.cmd_verify(
                    argparse_ns(db=str(db))), 0)
                # release gate: admitted/production_activation pinned 0
                with closing(sqlite3.connect(str(db))) as con:
                    scope = con.execute(
                        "SELECT admitted, production_activation "
                        "FROM release_scope").fetchall()
                self.assertEqual(scope, [(0, 0)])
                # rollback: removing the staging DB loses nothing else
                db.unlink()
                self.assertFalse(db.exists())
            finally:
                m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV, \
                    m.MISMATCH_CSV, m.SUMMARY_JSON = saved

    def test_verify_rejects_tampered_diagnostics(self):
        for table, statement in (
                ("symbol_conflicts",
                 "UPDATE symbol_conflicts SET conflict_values='tampered'"),
                ("control_mismatches",
                 "UPDATE control_mismatches SET class='material'")):
            with self.subTest(table=table), tempfile.TemporaryDirectory() as td:
                td = Path(td)
                saved = (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                         m.MISMATCH_CSV, m.SUMMARY_JSON)
                m.BARS_CSV, m.CONTROLS_CSV = td / m.BARS_CSV.name, \
                    td / m.CONTROLS_CSV.name
                m.CONFLICTS_CSV, m.MISMATCH_CSV = \
                    td / m.CONFLICTS_CSV.name, td / m.MISMATCH_CSV.name
                m.SUMMARY_JSON = td / m.SUMMARY_JSON.name
                try:
                    self._fixture_csvs(td)
                    db = td / "staging.sqlite"
                    m.cmd_stage(argparse_ns(db=str(db)))
                    with closing(sqlite3.connect(str(db))) as con:
                        con.execute(statement)
                        con.commit()
                    with self.assertRaises(ValueError):
                        m.cmd_verify(argparse_ns(db=str(db)))
                finally:
                    (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                     m.MISMATCH_CSV, m.SUMMARY_JSON) = saved

    def test_stage_rejects_mixed_evidence_set(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            saved = (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                     m.MISMATCH_CSV, m.SUMMARY_JSON)
            m.BARS_CSV, m.CONTROLS_CSV = td / m.BARS_CSV.name, \
                td / m.CONTROLS_CSV.name
            m.CONFLICTS_CSV, m.MISMATCH_CSV = \
                td / m.CONFLICTS_CSV.name, td / m.MISMATCH_CSV.name
            m.SUMMARY_JSON = td / m.SUMMARY_JSON.name
            try:
                self._fixture_csvs(td)
                with m.CONFLICTS_CSV.open("a") as fh:
                    fh.write("2015-02-18,ADBL,volume,100|101,aa|bb\n")
                with self.assertRaises(ValueError):
                    m.cmd_stage(argparse_ns(db=str(td / "staging.sqlite")))
            finally:
                (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                 m.MISMATCH_CSV, m.SUMMARY_JSON) = saved

    def test_verify_rejects_tampered_db(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            saved = (m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV,
                     m.MISMATCH_CSV, m.SUMMARY_JSON)
            m.BARS_CSV, m.CONTROLS_CSV = td / m.BARS_CSV.name, \
                td / m.CONTROLS_CSV.name
            m.CONFLICTS_CSV, m.MISMATCH_CSV = \
                td / m.CONFLICTS_CSV.name, td / m.MISMATCH_CSV.name
            m.SUMMARY_JSON = td / m.SUMMARY_JSON.name
            try:
                self._fixture_csvs(td)
                db = td / "staging.sqlite"
                m.cmd_stage(argparse_ns(db=str(db)))
                with closing(sqlite3.connect(str(db))) as con:
                    con.execute("UPDATE recovered_bars SET close='1' "
                                "WHERE symbol='ADBL'")
                    con.commit()
                with self.assertRaises(ValueError):
                    m.cmd_verify(argparse_ns(db=str(db)))
            finally:
                m.BARS_CSV, m.CONTROLS_CSV, m.CONFLICTS_CSV, \
                    m.MISMATCH_CSV, m.SUMMARY_JSON = saved


def argparse_ns(**kw):
    import argparse
    return argparse.Namespace(**kw)


if __name__ == "__main__":
    unittest.main()
