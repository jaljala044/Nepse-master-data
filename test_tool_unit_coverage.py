"""Unit tests for pure functions in evidence tools lacking dedicated
coverage. Synthetic inputs only; no evidence files required."""
import csv
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from tools.gap_key_floorsheet_ohlcv_derivation import aggregate
from tools.floorsheet_mismatch_basis_classification import classify_group
from tools.two_source_consensus import level_from_flags
from tools.kaggle_floorsheet_ohlcv_reconciliation import load_ohlcv, _f
from tools.pre2024_gap_floorsheet_hlc import date_of


class AggregateTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(aggregate([]), ({}, {}))

    def test_raw_and_lot_split(self):
        trades = [("t1", 5, Decimal("100")), ("t2", 20, Decimal("110")),
                  ("t3", 15, Decimal("90"))]
        raw, lot = aggregate(trades)
        self.assertEqual(raw["open"], "100")
        self.assertEqual(raw["high"], "110")
        self.assertEqual(raw["low"], "90")
        self.assertEqual(raw["close"], "90")
        self.assertEqual(raw["volume"], 40)
        self.assertEqual(raw["n_trades"], 3)
        # lot filter drops the qty=5 trade
        self.assertEqual(lot["volume"], 35)
        self.assertEqual(lot["n_trades"], 2)
        self.assertEqual(lot["open"], "110")

    def test_time_ordering(self):
        trades = [("t2", 10, Decimal("50")), ("t1", 10, Decimal("60"))]
        raw, _ = aggregate(trades)
        self.assertEqual(raw["open"], "60")
        self.assertEqual(raw["close"], "50")


class ClassifyGroupTest(unittest.TestCase):
    def _rows(self, n, ratio, vol="1"):
        return [{"vol_match": vol, "fs_c": "100", "bar_c": str(100 * ratio),
                 "bar_h": "1", "bar_l": "1", "bar_vol": "1", "fs_h": "1",
                 "fs_l": "1", "fs_vol": "1", "symbol": "X", "date": "2020-01-01",
                 "src": "s"} for _ in range(n)]

    def test_constant_ratio(self):
        rows = self._rows(10, 0.5)
        out = classify_group(rows)
        self.assertTrue(all(v == "PRICE_BASIS_CONSTANT_RATIO" for _, _, v in out))

    def test_session_unconfirmed(self):
        rows = self._rows(10, 0.5, vol="0")
        out = classify_group(rows)
        self.assertTrue(all(v == "SESSION_UNCONFIRMED" for _, _, v in out))

    def test_genuine_anomaly_small_group(self):
        rows = self._rows(3, 1.7)
        out = classify_group(rows)
        self.assertTrue(all(v == "GENUINE_ANOMALY" for _, _, v in out))

    def test_nonpositive(self):
        rows = [{"vol_match": "1", "fs_c": "100", "bar_c": "0",
                 "bar_h": "1", "bar_l": "1", "bar_vol": "1", "fs_h": "1",
                 "fs_l": "1", "fs_vol": "1", "symbol": "X",
                 "date": "2020-01-01", "src": "s"}]
        out = classify_group(rows)
        self.assertEqual(out[0][2], "NONPOSITIVE_PRICE")


class LevelFromFlagsTest(unittest.TestCase):
    def test_ohlc(self):
        f = {k: True for k in ("open_match", "high_match", "low_match", "close_match")}
        self.assertEqual(level_from_flags(f), "ohlc")

    def test_hlc(self):
        f = {"open_match": False, "high_match": True, "low_match": True,
             "close_match": True}
        self.assertEqual(level_from_flags(f), "hlc")

    def test_close_only(self):
        self.assertEqual(level_from_flags({"close_match": True}), "close")

    def test_none(self):
        self.assertIsNone(level_from_flags({"open_match": True}))


class LoadOhlcvTest(unittest.TestCase):
    def test_load_and_key(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bars.csv"
            with open(p, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["symbol", "trade_date", "open", "high", "low",
                            "close", "volume"])
                w.writerow(["ABC", "2020-01-02", "1", "2", "1", "2", "10"])
            bars = load_ohlcv(p, "volume")
            self.assertIn(("ABC", "2020-01-02"), bars)
            self.assertEqual(bars[("ABC", "2020-01-02")][1], 2.0)

    def test_missing_file(self):
        self.assertEqual(load_ohlcv(Path("/nonexistent/x.csv"), "volume"), {})

    def test_f_helper(self):
        self.assertIsNone(_f("abc"))
        self.assertEqual(_f("1.5"), 1.5)
        self.assertIsNone(_f(""))


class DateOfTest(unittest.TestCase):
    def test_iso(self):
        class P:
            name = "2014_05_05_floorsheet.csv"
        self.assertEqual(date_of(P()), "2014-05-05")


if __name__ == "__main__":
    unittest.main()
