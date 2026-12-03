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


class OfficialFieldResolutionVerdictTest(unittest.TestCase):
    def test_match_official(self):
        from tools.nepse_official_field_resolution import verdict
        self.assertEqual(verdict("483.0", "483.0", "480.0"), "MATCH_OFFICIAL")

    def test_match_prev_close(self):
        from tools.nepse_official_field_resolution import verdict
        self.assertEqual(verdict("480.0", "483.0", "480.0"), "MATCH_PREV_CLOSE")

    def test_mismatch(self):
        from tools.nepse_official_field_resolution import verdict
        self.assertEqual(verdict("481.0", "483.0", "480.0"), "MISMATCH")

    def test_missing(self):
        from tools.nepse_official_field_resolution import verdict
        self.assertEqual(verdict("", "483.0", "480.0"), "MISSING")
        self.assertEqual(verdict("481.0", None, "480.0"), "MISSING")

    def test_numeric_normalization(self):
        from tools.nepse_official_field_resolution import verdict
        self.assertEqual(verdict("483", "483.0", None), "MATCH_OFFICIAL")


class ResidualCloseTest(unittest.TestCase):
    def test_within_tolerance(self):
        from tools.classify_residual_mismatches import close
        self.assertTrue(close(100.005, 100.0))
        self.assertFalse(close(100.02, 100.0))
        self.assertFalse(close(None, 100.0))


class CrossSourceNumTest(unittest.TestCase):
    def test_num(self):
        from tools.cross_source_agreement import _num
        self.assertEqual(_num("607"), 607)
        self.assertEqual(_num("607.5"), 607.5)
        self.assertIsNone(_num("abc"))
        self.assertIsNone(_num(None))


class ChukulBarsTest(unittest.TestCase):
    def test_npt_date_shift(self):
        import json, tempfile, os
        from tools.cross_source_agreement import chukul_bars, NPT
        from datetime import datetime, timezone, timedelta
        # 18:15 UTC = 00:00 NPT next day -> bar belongs to next calendar day
        ts = datetime(2024, 1, 2, 18, 15, tzinfo=timezone.utc).timestamp()
        doc = {"t": [ts], "o": [10], "h": [12], "l": [9], "c": [11]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            rows = list(chukul_bars(__import__("pathlib").Path(path)))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], "2024-01-03")
            self.assertEqual(rows[0][1:], (10, 12, 9, 11))
        finally:
            os.unlink(path)


class OddLotFsExtremesTest(unittest.TestCase):
    def test_min_qty_filter(self):
        import gzip, tempfile, os, csv
        from tools.odd_lot_low_reconciliation import fs_extremes
        rows = [
            {"stock_symbol": "AAA", "quantity": "5", "rate": "90"},
            {"stock_symbol": "AAA", "quantity": "50", "rate": "100"},
            {"stock_symbol": "AAA", "quantity": "30", "rate": "95"},
            {"stock_symbol": "BBB", "quantity": "5", "rate": "80"},
        ]
        with tempfile.NamedTemporaryFile("wb", suffix=".csv.gz", delete=False) as f:
            with gzip.open(f, "wt", newline="") as g:
                w = csv.DictWriter(g, fieldnames=["stock_symbol", "quantity", "rate"])
                w.writeheader()
                w.writerows(rows)
            path = f.name
        try:
            out = fs_extremes(__import__("pathlib").Path(path), {"AAA", "BBB"}, min_qty=10)
            self.assertEqual(out, {"AAA": 95.0})
        finally:
            os.unlink(path)


class AtoArchiveArbitrationTest(unittest.TestCase):
    def test_valid_ohlc(self):
        from tools.ato_archive_arbitration import valid_ohlc
        self.assertTrue(valid_ohlc(10, 12, 9, 11))
        self.assertTrue(valid_ohlc(9, 12, 9, 12))   # open==low, close==high ok
        self.assertFalse(valid_ohlc(8, 12, 9, 11))  # open below low
        self.assertFalse(valid_ohlc(13, 12, 9, 11)) # close above high
        self.assertFalse(valid_ohlc(10, 8, 9, 11))  # high < low
        self.assertFalse(valid_ohlc("x", 12, 9, 11))


class RepeatPairNormTest(unittest.TestCase):
    def test_norm_num(self):
        from tools.repeat_pair_adjudication import norm_num, ohlc_key
        self.assertEqual(norm_num("607.0"), "607")
        self.assertEqual(norm_num("607.5"), "607.5")
        self.assertEqual(norm_num("abc"), "abc")
        self.assertEqual(ohlc_key({"open": "1", "high": "2", "low": "1", "close": "2"}),
                         ("1", "2", "1", "2"))


class DiscrepancyDecTest(unittest.TestCase):
    def test_dec(self):
        from tools.official_archive_discrepancy_adjudication import _dec
        from decimal import Decimal
        self.assertEqual(_dec("1.5"), Decimal("1.5"))
        self.assertIsNone(_dec("abc"))
        self.assertIsNone(_dec(None))


class ExceptionRegisterFloorsheetAuditTest(unittest.TestCase):
    def test_symbol_stats_hf_and_kaggle(self):
        import gzip, tempfile, os, csv
        from tools.exception_register_floorsheet_audit import symbol_stats
        # kaggle-format file
        kaggle = "#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date\n" \
                 "1,202401014200001,AAA,1,2,5,100.0,500.0,2024-01-01\n" \
                 "2,202401014200002,AAA,1,2,50,110.0,5500.0,2024-01-01\n" \
                 "3,202401014200003,AAA,1,2,20,90.0,1800.0,2024-01-01\n" \
                 "4,202401014200004,BBB,1,2,10,50.0,500.0,2024-01-01\n"
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write(kaggle); kp = f.name
        try:
            st = symbol_stats(__import__("pathlib").Path(kp), "kaggle", "AAA")
            self.assertEqual(st["n_contracts"], 3)
            self.assertEqual(st["volume"], 75.0)
            self.assertEqual(st["high"], 110.0)
            self.assertEqual(st["low"], 90.0)
            self.assertEqual(st["open_first_contract"], 100.0)
            self.assertEqual(st["close_last_contract"], 90.0)
            # vwap ex-odd-lot: only qty>=10 rows -> (110*50+90*20)/70
            self.assertAlmostEqual(st["vwap_ex_oddlot"], (5500+1800)/70)
            self.assertIsNone(symbol_stats(__import__("pathlib").Path(kp), "kaggle", "ZZZ"))
        finally:
            os.unlink(kp)

    def test_close_tolerance(self):
        from tools.exception_register_floorsheet_audit import close
        self.assertTrue(close(100.01, 100.0))
        self.assertFalse(close(100.03, 100.0))
        self.assertFalse(close(None, 1.0))
