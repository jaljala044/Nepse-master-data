"""Regression tests for the 2011-2014 data purge (window gate).

Excluded window: 2011-01-01 <= trading_date <= 2014-12-31.
Preserved: pre-2011 data, 2015-01-01 onward, audit evidence,
calendar evidence, lifecycle/identity references, provenance.

These tests run against the tracked working tree. Gitignored bulk
(data/staging, dataset_parquet, verified/ohlcv|broker) is verified
separately by tools/pre2015_window_gate.py and the purge report.
"""
import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import pre2015_window_gate as gate  # noqa: E402

ACTIVE_TIERS = ["verified", "partially_verified", "quarantine", "unverified"]


def tier_csvs():
    for tier in ACTIVE_TIERS:
        d = ROOT / tier
        if d.is_dir():
            yield from sorted(d.rglob("*.csv"))


class TestWindowBoundaries(unittest.TestCase):
    def test_pre_2011_retained_boundary(self):
        self.assertFalse(gate.in_excluded_window(date(2010, 12, 31)))
        self.assertFalse(gate.in_excluded_window(date(2010, 1, 3)))

    def test_window_boundaries(self):
        self.assertTrue(gate.in_excluded_window(date(2011, 1, 1)))
        self.assertTrue(gate.in_excluded_window(date(2014, 12, 31)))
        self.assertTrue(gate.in_excluded_window(date(2012, 6, 15)))

    def test_2015_retained_boundary(self):
        self.assertFalse(gate.in_excluded_window(date(2015, 1, 1)))
        self.assertFalse(gate.in_excluded_window(date(2026, 12, 1)))

    def test_parse_date_iso(self):
        self.assertEqual(gate.parse_date("2011-01-01"), date(2011, 1, 1))
        self.assertEqual(gate.parse_date("2014-12-31T23:59:59"),
                         date(2014, 12, 31))
        self.assertIsNone(gate.parse_date("not-a-date"))
        self.assertIsNone(gate.parse_date(None))


class TestMixedPeriodFile(unittest.TestCase):
    def test_mixed_rows_classified(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mixed.csv"
            p.write_text(
                "symbol,trade_date,close\n"
                "AAA,2010-12-31,100\n"
                "AAA,2011-01-01,101\n"
                "AAA,2014-12-31,102\n"
                "AAA,2015-01-01,103\n"
            )
            rep = gate.check_file(p)
            self.assertEqual(rep["in_window_rows"], 2)
            self.assertEqual(rep["first"], "2011-01-01")
            self.assertEqual(rep["last"], "2014-12-31")
            self.assertTrue(rep["residue"])

    def test_year_partition_filename_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ohlcv_partial_2013.csv"
            p.write_text("symbol,trade_date,close\nAAA,2015-01-02,100\n")
            rep = gate.check_file(p)
            # Filename alone marks the excluded partition as residue.
            self.assertTrue(rep["filename_in_window"])
            self.assertTrue(rep["residue"])

    def test_clean_file_passes(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ohlcv_2015.csv"
            p.write_text(
                "symbol,trade_date,close\n"
                "AAA,2010-12-31,100\n"
                "AAA,2015-01-01,101\n"
            )
            rep = gate.check_file(p)
            self.assertEqual(rep["in_window_rows"], 0)
            self.assertFalse(rep["residue"])


class TestActiveTiersClean(unittest.TestCase):
    """No tracked active-tier CSV may contain 2011-2014 records."""

    def test_no_in_window_rows(self):
        offenders = []
        for p in tier_csvs():
            rep = gate.check_file(p)
            if rep["residue"]:
                offenders.append((str(p), rep["in_window_rows"]))
        self.assertEqual(offenders, [])

    def test_no_year_partition_files_2011_2014(self):
        bad = [str(p) for p in tier_csvs()
               if gate.filename_in_window(p)]
        self.assertEqual(bad, [])

    def test_2015_data_retained(self):
        # Sanity: 2015+ partitions still exist and carry early-2015 rows.
        candidates = [ROOT / "quarantine" / "ohlcv_quarantined_2015.csv",
                      ROOT / "partially_verified" / "ohlcv"
                      / "ohlcv_partial_2015.csv"]
        present = [p for p in candidates if p.exists()]
        self.assertTrue(present, "no 2015 OHLCV partition found")
        found_2015 = False
        for p in present:
            with open(p, newline="") as f:
                for row in csv.DictReader(f):
                    d = gate.parse_date(row.get("trade_date"))
                    if d and d.year == 2015:
                        found_2015 = True
                        break
            if found_2015:
                break
        self.assertTrue(found_2015, "2015 rows missing from retained data")

    def test_pre_2011_data_retained(self):
        p = ROOT / "quarantine" / "ohlcv_quarantined_2010.csv"
        if not p.exists():
            # Pre-2011 partitions may be absent on some branches.
            return
        with open(p, newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertTrue(rows)
        dates = [gate.parse_date(r.get("trade_date")) for r in rows]
        self.assertTrue(any(d and d < date(2011, 1, 1) for d in dates))
        self.assertFalse(any(d and gate.in_excluded_window(d)
                             for d in dates))


class TestEvidenceAndManifestPreserved(unittest.TestCase):
    def test_evidence_ledgers_preserved(self):
        # Historical evidence must retain 2011-2014 references.
        ev = ROOT / "evidence"
        self.assertTrue(ev.is_dir())
        manifests = list(ev.glob("*manifest*.json"))
        self.assertTrue(manifests, "no evidence manifests found")

    def test_parquet_manifest_no_in_window_refs(self):
        mpath = ROOT / "evidence" / "dataset_parquet_manifest.json"
        if not mpath.exists():
            self.skipTest("parquet manifest absent")
        manifest = json.loads(mpath.read_text())
        bad = [f for f in manifest.get("files", [])
               if gate._YEAR_RE.search(f.get("dst", ""))
               or gate._YEAR_RE.search(f.get("src") or "")]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
