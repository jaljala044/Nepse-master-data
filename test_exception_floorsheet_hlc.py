"""Unit tests for tools/exception_floorsheet_hlc_resolution.py."""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tools.exception_floorsheet_hlc_resolution import fs_symbol_stats

HEADER = "#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date\n"


class FsSymbolStatsTest(unittest.TestCase):
    def _write(self, td, rows):
        p = Path(td) / "day.csv"
        p.write_text(HEADER + "".join(rows))
        return p

    def test_aggregates_all_and_ex_odd_lot(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, [
                "1,1,AAA,1,2,5,85.0,425,2020-01-01\n",    # odd-lot low print
                "2,2,AAA,1,2,50,90.0,4500,2020-01-01\n",
                "3,3,AAA,1,2,50,95.0,4750,2020-01-01\n",
                "4,4,BBB,1,2,50,70.0,3500,2020-01-01\n",
            ])
            agg = fs_symbol_stats(p, {"AAA", "BBB"})
        a = agg["AAA"]
        self.assertEqual((a["n"], a["min"], a["max"], a["last"], a["vol"]),
                         (3, 85.0, 95.0, 95.0, 105))
        # ex-odd-lot excludes the qty-5 print at 85
        self.assertEqual((a["min_x"], a["max_x"], a["vol_x"]), (90.0, 95.0, 100))
        self.assertEqual(agg["BBB"]["min"], 70.0)

    def test_ignores_unrequested_symbols_and_bad_rows(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, [
                "1,1,ZZZ,1,2,50,10.0,500,2020-01-01\n",
                "2,2,AAA,1,2,50,,500,2020-01-01\n",   # missing rate
                "3,3,AAA,1,2,50,11.0,550,2020-01-01\n",
            ])
            agg = fs_symbol_stats(p, {"AAA"})
        self.assertNotIn("ZZZ", agg)
        self.assertEqual(agg["AAA"]["n"], 1)
        self.assertEqual(agg["AAA"]["max"], 11.0)


if __name__ == "__main__":
    unittest.main()
