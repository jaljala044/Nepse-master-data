import unittest
from range_conflict_ledger import classify_range,build_hold_row

class RangeLedgerTests(unittest.TestCase):
    def test_inverted_range(self):
        self.assertEqual(classify_range("99","100","100","102"),"HIGH_BELOW_LOW_FIELD_CONFLICT")
    def test_open_outside(self):
        self.assertEqual(classify_range("665","617","605","665"),"OPEN_OR_CLOSE_OUTSIDE_RANGE")
    def test_zero(self):
        self.assertEqual(classify_range("307","301","0","307"),"NONPOSITIVE_PRICE_FIELD")
    def test_valid(self):
        self.assertEqual(classify_range("665","617","617","665"),"GEOMETRY_VALID")
    def test_hold_no_repair(self):
        r=build_hold_row("SKBBL","2013-10-09","a"*64,42,{"open":"605","high":"665","low":"617","close":"665"})
        self.assertIsNone(r["correction"])
        self.assertEqual(r["status"],"HOLD")
