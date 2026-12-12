import unittest
from dataclasses import replace
from decimal import Decimal as D

from tools.targeted_floorsheet import Trade, summarize, timestamp_extrema, validate_trades

DAY = "2022-07-22"
ONE = Trade(DAY, "20220722001", "EXAMPLE", "42", "47", 9, D("336"), D("3024"))
TWO = Trade(DAY, "20220722002", "EXAMPLE", "11", "13", 10, D("339"), D("3390"))


class FloorsheetTests(unittest.TestCase):
    def test_amounts_are_summed_and_small_lots_remain_visible(self):
        validate_trades([TWO, ONE], DAY)
        self.assertEqual(summarize([TWO, ONE])["turnover"], D("6414"))
        self.assertEqual(summarize([TWO, ONE])["volume"], 19)
        self.assertEqual(summarize([ONE])["volume"], 9)

    def test_no_rows_means_unknown_volume_and_turnover(self):
        self.assertIsNone(summarize([])["volume"])
        self.assertIsNone(summarize([])["turnover"])

    def test_rejects_duplicate_wrong_date_amount_and_bad_quantity(self):
        for rows in ([ONE, ONE], [replace(ONE, contract="20220721001")],
                     [replace(ONE, amount=D("3025"))], [replace(ONE, qty=0)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate_trades(rows, DAY)

    def test_requires_timestamps_and_orders_by_execution_time(self):
        self.assertEqual(timestamp_extrema([TWO, ONE], DAY), (None, None))
        one = replace(ONE, timestamp=DAY + " 10:00:00")
        two = replace(TWO, timestamp=DAY + " 09:00:00")
        self.assertEqual(timestamp_extrema([one, two], DAY), (D("339"), D("336")))
        self.assertEqual(timestamp_extrema([one, replace(two, timestamp=one.timestamp)], DAY),
                         (None, None))


if __name__ == "__main__":
    unittest.main()
