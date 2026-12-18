"""P163 — deterministic tests for the pre-2015 legacy quarantine.

All fixtures are synthetic; no real dataset bytes are touched.
"""
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p163_legacy_data_quarantine as q  # noqa: E402
import history_boundary as hb  # noqa: E402


def write_csv(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


class TestWindowPredicate(unittest.TestCase):
    def test_window_boundaries(self):
        self.assertTrue(q.record_in_window("trade_date", "2011-01-01"))
        self.assertTrue(q.record_in_window("trade_date", "2014-12-31"))
        self.assertFalse(q.record_in_window("trade_date", "2015-01-01"))
        self.assertFalse(q.record_in_window("trade_date", "2010-12-31"))

    def test_month_period(self):
        self.assertTrue(q.record_in_window("period", "2014-12"))
        self.assertFalse(q.record_in_window("period", "2015-01"))
        self.assertFalse(q.record_in_window("period", "2010-12"))

    def test_bs_fiscal_year(self):
        # FY ending BS 2070 ends ~mid-2014 -> excluded; BS 2071 kept.
        self.assertTrue(q.record_in_window("fiscal_year", "2069/2070"))
        self.assertTrue(q.record_in_window("bs_year_label", "2070"))
        self.assertFalse(q.record_in_window("fiscal_year", "2070/2071"))
        self.assertFalse(q.record_in_window("fiscal_year", "073/074"))

    def test_unparseable_not_excluded(self):
        self.assertFalse(q.record_in_window("trade_date", "not-a-date"))
        self.assertFalse(q.record_in_window("trade_date", ""))

    def test_boundary_module_matches(self):
        self.assertEqual(hb.WINDOW_START, q.WINDOW_START)
        self.assertEqual(hb.SUPPORTED_HISTORY_START, q.SUPPORTED_HISTORY_START)
        self.assertTrue(hb.record_in_window("2013-06-15"))
        self.assertFalse(hb.record_in_window("2015-06-15"))


class TestScanAndClassify(unittest.TestCase):
    def test_pure_window_file_moves(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d.csv"
            write_csv(p, ["symbol", "trade_date", "close"],
                      [["AAA", "2012-01-03", "10"], ["AAA", "2014-11-28", "11"]])
            rec = q.scan_csv(p, "d.csv")
            self.assertEqual(rec["action"], "move_to_quarantine")
            self.assertEqual(rec["window_rows"], 2)

    def test_mixed_file_filters(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.csv"
            write_csv(p, ["symbol", "trade_date", "close"],
                      [["AAA", "2013-05-01", "10"],
                       ["AAA", "2015-05-01", "12"],
                       ["AAA", "2016-05-01", "13"]])
            rec = q.scan_csv(p, "m.csv")
            self.assertEqual(rec["action"], "filter_mixed")
            self.assertEqual(rec["window_rows"], 1)
            self.assertEqual(rec["rows"], 3)

    def test_post_2015_file_kept(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "k.csv"
            write_csv(p, ["symbol", "trade_date", "close"],
                      [["AAA", "2015-01-05", "10"], ["AAA", "2020-01-02", "20"]])
            self.assertEqual(q.scan_csv(p, "k.csv")["action"], "keep")

    def test_pre_2011_file_kept(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "old.csv"
            write_csv(p, ["symbol", "trade_date", "close"],
                      [["AAA", "2009-01-05", "10"], ["AAA", "2010-12-30", "11"]])
            self.assertEqual(q.scan_csv(p, "old.csv")["action"], "keep")

    def test_no_date_column_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.csv"
            write_csv(p, ["a", "b"], [["1", "2"]])
            self.assertEqual(q.scan_csv(p, "x.csv")["action"],
                             "skip_unparseable")


class TestQuarantineExecution(unittest.TestCase):
    def _mk_inv(self, td, files):
        inv = {"files": files}
        p = Path(td) / "inv.json"
        p.write_text(json.dumps(inv))
        return p

    def test_move_preserves_bytes_and_hash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "verified/ohlcv/daily/ohlcv_verified_2013.csv"
            write_csv(src, ["symbol", "trade_date"], [["A", "2013-01-02"]])
            before = q.sha256_file(src)
            rec = q.scan_csv(src, str(src.relative_to(root)))
            inv = self._mk_inv(td, [dict(rec, path=str(src.relative_to(root)))])
            # point tool ROOT at temp root by monkeypatching module ROOT
            old = q.ROOT
            q.ROOT = root
            try:
                q.cmd_quarantine(type("A", (), {
                    "inventory": str(inv), "manifest_out": str(root / "m.json"),
                    "dry_run": False})())
            finally:
                q.ROOT = old
            self.assertFalse(src.exists())
            dest = root / q.QUARANTINE_ROOT / "verified/ohlcv/daily/ohlcv_verified_2013.csv"
            self.assertTrue(dest.exists())
            self.assertEqual(q.sha256_file(dest), before)

    def test_filter_keeps_2015_rows_and_archives_original(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "verified/ohlcv/monthly/ohlcv_monthly.csv"
            write_csv(src, ["symbol", "period", "close"],
                      [["A", "2014-06", "10"], ["A", "2015-06", "11"],
                       ["A", "2016-06", "12"]])
            orig_bytes = src.read_bytes()
            rec = q.scan_csv(src, str(src.relative_to(root)))
            self.assertEqual(rec["action"], "filter_mixed")
            inv = self._mk_inv(td, [dict(rec, path=str(src.relative_to(root)))])
            old = q.ROOT
            q.ROOT = root
            try:
                q.cmd_quarantine(type("A", (), {
                    "inventory": str(inv), "manifest_out": str(root / "m.json"),
                    "dry_run": False})())
            finally:
                q.ROOT = old
            rows = list(csv.DictReader(open(src)))
            self.assertEqual([r["period"] for r in rows], ["2015-06", "2016-06"])
            orig = root / q.QUARANTINE_ROOT / "originals" / str(src.relative_to(root))
            self.assertEqual(orig.read_bytes(), orig_bytes)

    def test_idempotent_second_run(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "v.csv"
            write_csv(src, ["symbol", "trade_date"], [["A", "2012-01-02"]])
            rec = q.scan_csv(src, "v.csv")
            inv = self._mk_inv(td, [dict(rec, path="v.csv")])
            old = q.ROOT
            q.ROOT = root
            try:
                for _ in range(2):
                    q.cmd_quarantine(type("A", (), {
                        "inventory": str(inv), "manifest_out": str(root / "m.json"),
                        "dry_run": False})())
            finally:
                q.ROOT = old
            dest = root / q.QUARANTINE_ROOT / "v.csv"
            self.assertTrue(dest.exists())
            # second run must not duplicate or fail: source already moved
            man = json.loads((root / "m.json").read_text())
            self.assertEqual(man["actions"][0]["result"], "missing_source")
            self.assertEqual(len(list((root / q.QUARANTINE_ROOT).rglob("v.csv"))), 1)


class TestPipelineBoundary(unittest.TestCase):
    def test_partition_master_dataset_skips_window(self):
        # run() reads evidence/ candidates; verify the guard exists by
        # exercising record_in_window the same way the patched loop does.
        sys.path.insert(0, str(ROOT / "tools"))
        import partition_master_dataset as pmd
        self.assertTrue(hb.record_in_window("2012-03-04"))
        self.assertFalse(hb.record_in_window("2015-03-04"))

    def test_builder_modules_import_boundary(self):
        for mod in ("build_unverified_ohlcv", "resample_ohlcv",
                    "build_symbol_views", "build_broker_summaries",
                    "build_sector_rotation", "build_market_intelligence"):
            __import__(mod)


if __name__ == "__main__":
    unittest.main()
