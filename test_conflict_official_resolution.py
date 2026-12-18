"""Unit tests for tools/conflict_official_resolution.py arbitration logic."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tools.conflict_official_resolution import (
    fs_aggregate_yone, fs_day, fs_verdict, ohlc_tuple,
)


class FsVerdictTest(unittest.TestCase):
    def test_chukul_favored_on_strictly_more_matches(self):
        ch = (10.0, 12.0, 9.0, 11.0)
        ss = (10.0, 12.0, 9.0, 10.5)
        fs_bar = (10.0, 12.0, 9.0, 11.0)
        verdict, derived, favors = fs_verdict(ch, ss, fs_bar)
        self.assertEqual(favors, "CHUKUL")
        self.assertIn("CHUKUL", verdict)
        self.assertEqual(derived, "10.0/12.0/9.0/11.0")

    def test_ss_favored(self):
        ch = (10.0, 12.0, 9.0, 11.0)
        ss = (10.0, 12.0, 9.0, 10.5)
        fs_bar = (10.0, 12.0, 9.0, 10.5)
        _, _, favors = fs_verdict(ch, ss, fs_bar)
        self.assertEqual(favors, "SS")

    def test_tie_is_inconclusive(self):
        ch = (10.0, 12.0, 9.0, 11.0)
        ss = (10.0, 12.0, 8.0, 11.0)
        fs_bar = (10.0, 12.0, 8.5, 11.0)
        verdict, _, favors = fs_verdict(ch, ss, fs_bar)
        self.assertEqual(favors, "TIE")
        self.assertIn("TIE", verdict)

    def test_no_floorsheet_data(self):
        verdict, derived, favors = fs_verdict((1, 2, 3, 4), (1, 2, 3, 5), None)
        self.assertEqual((verdict, derived, favors), ("FS_NO_DATA", "", "NO_DATA"))

    def test_close_only_difference_still_counts(self):
        # Only the last field differs between the two archives.
        ch = (10, 12, 9, 11)
        ss = (10, 12, 9, 10)
        fs_bar = (10, 12, 9, 11)
        _, _, favors = fs_verdict(ch, ss, fs_bar)
        self.assertEqual(favors, "CHUKUL")


class OhlcTupleTest(unittest.TestCase):
    def test_normalizes_numeric_strings(self):
        self.assertEqual(ohlc_tuple("10", "12.0", "9", "11.5"),
                         (10, 12.0, 9, 11.5))

    def test_bad_value_becomes_none(self):
        self.assertIsNone(ohlc_tuple("x", "1", "1", "1")[0])


class FsAggregateYoneTest(unittest.TestCase):
    def test_maps_stock_id_and_aggregates(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2026-01-01.json"
            p.write_text(json.dumps({
                "transactions": [
                    [1, 154, 1, 2, 5, 100.0, 500.0, ""],
                    [2, 154, 3, 4, 5, 105.5, 527.5, ""],
                    [3, 154, 5, 6, 5, 102.0, 510.0, ""],
                    [4, 999, 1, 1, 1, 50.0, 50.0, ""],  # unmapped id
                ]}))
            agg = fs_aggregate_yone(p, {154: "CHCL"})
        self.assertIn("CHCL", agg)
        self.assertNotIn(999, agg)
        first, hi, lo, last, trades, qty = agg["CHCL"]
        self.assertEqual((first, hi, lo, last, trades, qty),
                         (100.0, 105.5, 100.0, 102.0, 3, 15.0))

    def test_fs_day_returns_empty_for_missing_date(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(fs_day(Path(td), "1999-01-01", {}), {})


if __name__ == "__main__":
    unittest.main()


class OddLotFsExtremesTest(unittest.TestCase):
    def test_min_qty_filter(self):
        import gzip
        import tempfile
        from tools.odd_lot_low_reconciliation import fs_extremes
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2024-01-02.csv.gz"
            with gzip.open(p, "wt", encoding="utf-8") as f:
                f.write("contract_no,calculation_date,time,stock_symbol,"
                        "sector,buyer,seller,quantity,rate,amount,id\n")
                f.write("1,2024-01-02,10:00,AAA,X,1,2,5,85.0,425,1\n")
                f.write("2,2024-01-02,10:01,AAA,X,1,2,50,90.0,4500,2\n")
                f.write("3,2024-01-02,10:02,BBB,X,1,2,5,80.0,400,3\n")
            all_low = fs_extremes(p, {"AAA", "BBB"}, 0)
            adj = fs_extremes(p, {"AAA", "BBB"}, 10)
        self.assertEqual(all_low["AAA"], 85.0)  # odd-lot print sets raw low
        self.assertEqual(all_low["BBB"], 80.0)
        self.assertEqual(adj["AAA"], 90.0)       # qty-5 AAA trade at 100 excluded
        self.assertNotIn("BBB", adj)             # BBB only traded odd-lot
