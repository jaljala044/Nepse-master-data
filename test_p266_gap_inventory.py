#!/usr/bin/env python3
"""P266 gap-inventory regression tests.

Verifies the inventory is EXACT (counts recomputed independently from the
committed source evidence, not from the tool's own counters) and that
every row carries the required directive fields with admitted_records=0.
"""
import csv
import importlib.util
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "p266", ROOT / "tools" / "p266_gap_inventory_2015_2016.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = _load()
EVID = ROOT / "evidence"


def _inventory_rows():
    p = EVID / "p266_gap_inventory_2015_2016_2026-12-01.csv"
    with p.open(newline="") as fh:
        return list(csv.DictReader(fh))


class TestIndependentCounts(unittest.TestCase):
    """Recompute expected counts straight from source files."""

    def test_missing_floorsheet_dates(self):
        val = json.loads(
            (EVID / "validation_2015_2026_2026-11-30.json").read_text())
        expected = {d for d in val["floorsheet"]["missing_dates"]
                    if d[:4] in ("2015", "2016")}
        rows = [r for r in _inventory_rows()
                if r["category"] == "FS_DATE_MISSING"]
        self.assertEqual({r["trade_date"] for r in rows}, expected)
        self.assertEqual(len(rows), len(expected))

    def test_contract_exception_rows(self):
        n = 0
        with (EVID / "p131_contract_exception_ledger_2026-11-30" /
              "exception_rows.csv").open(newline="") as fh:
            for r in csv.DictReader(fh):
                if r["trade_date"][:4] in ("2015", "2016"):
                    n += 1
        rows = [r for r in _inventory_rows()
                if r["category"] == "CONTRACT_ROW_EXCEPTION"]
        self.assertEqual(len(rows), n)

    def test_ohlcv_conflict_rows(self):
        classes = {"price_mismatch", "mixed_mismatch",
                   "close_semantics_difference", "volume_mismatch"}
        n = 0
        with (EVID / "p240_reconciliation_register.csv").open(
                newline="") as fh:
            for r in csv.DictReader(fh):
                if r["date"][:4] in ("2015", "2016") \
                        and r["class"] in classes:
                    n += 1
        rows = [r for r in _inventory_rows()
                if r["category"] == "OHLCV_RECONCILIATION_CONFLICT"]
        self.assertEqual(len(rows), n)

    def test_presence_gap_rows(self):
        n = 0
        with (EVID / "gap_key_floorsheet_presence_2026-11-29.csv").open(
                newline="") as fh:
            for r in csv.DictReader(fh):
                if r["trade_date"][:4] in ("2015", "2016"):
                    n += 1
        rows = [r for r in _inventory_rows()
                if r["category"] == "FLOORSHEET_PRESENCE_GAP"]
        self.assertEqual(len(rows), n)

    def test_session_rows_deduplicated(self):
        # p198 open_session_no_bars dates must appear exactly once even
        # though p157 lists the same sessions.
        p157 = json.loads(
            (EVID / "p157_ohlcv_coverage_2026-12-01.json").read_text())
        p157_16 = {d for d in p157["sessions_missing_all_bars"]
                   if d[:4] in ("2015", "2016")}
        rows = [r for r in _inventory_rows()
                if r["category"] == "SESSION_NO_BARS"]
        dates = [r["trade_date"] for r in rows]
        self.assertEqual(len(dates), len(set(dates)),
                         "duplicate session gap rows")
        self.assertTrue(p157_16 <= set(dates))

    def test_gap_ids_unique(self):
        ids = [r["gap_id"] for r in _inventory_rows()]
        self.assertEqual(len(ids), len(set(ids)))


class TestRowSchema(unittest.TestCase):
    REQUIRED = {"gap_id", "category", "year", "trade_date", "symbol",
                "permanent_identity", "dataset_type", "expected_value",
                "actual_value", "source_file", "validation_status",
                "reason_missing_or_disputed", "required_evidence",
                "recovery_method", "owner", "status", "evidence_refs",
                "admitted_records"}

    def test_every_row_has_all_fields(self):
        for r in _inventory_rows():
            missing = self.REQUIRED - set(r)
            self.assertFalse(missing, f"{r.get('gap_id')}: {missing}")
            self.assertEqual(r["admitted_records"], "0")
            self.assertTrue(r["gap_id"].startswith("P266-"))
            if r["trade_date"]:
                self.assertIn(r["trade_date"][:4], ("2015", "2016"))
                self.assertEqual(r["year"], r["trade_date"][:4])

    def test_no_estimated_counts(self):
        # expected/actual must be concrete values or explicit references,
        # never bare estimates.
        for r in _inventory_rows():
            for f in ("expected_value", "actual_value"):
                v = r[f]
                self.assertFalse(v.strip().lower().startswith(
                    ("approx", "about", "est.")),
                    f"{r['gap_id']}:{f} looks estimated: {v}")


class TestCollectorUnits(unittest.TestCase):
    def test_in_scope_helper(self):
        self.assertTrue(MOD._in_scope("2015-06-01"))
        self.assertTrue(MOD._in_scope("2016-12-31"))
        self.assertFalse(MOD._in_scope("2014-12-31"))
        self.assertFalse(MOD._in_scope("2017-01-01"))
        self.assertFalse(MOD._in_scope(""))

    def test_special_cases_present(self):
        rows = {r["gap_id"]: r for r in _inventory_rows()}
        for gid in ("P266-SPC-2016-04-05-SKDBL", "P266-SPC-2016-09-03",
                    "P266-SPC-2016-09-04"):
            self.assertIn(gid, rows)
            self.assertEqual(rows[gid]["category"],
                             "SPECIAL_CASE_REFERENCE")

    def test_2016_09_04_appears_in_calendar_and_special(self):
        rows = _inventory_rows()
        cal = [r for r in rows if r["gap_id"] == "P266-SEC-2016-09-04"]
        spc = [r for r in rows if r["gap_id"] == "P266-SPC-2016-09-04"]
        self.assertEqual(len(cal), 1)
        self.assertEqual(len(spc), 1)
        self.assertEqual(cal[0]["category"], "SESSION_CALENDAR_CONFLICT")


if __name__ == "__main__":
    unittest.main()
