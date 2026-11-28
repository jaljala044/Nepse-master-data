import unittest
from session_reconstruction import reconstruct

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(symbol="TEST",trade_date="2026-04-29",contract_id=str(i),timestamp=f"2026-04-29T{t}+05:45",session=s,event_type="EXECUTION",price=str(p),quantity="10",amount=str(p*10)) for i,(t,s,p) in enumerate([("10:45:00","PREOPEN",605),("11:00:00","REGULAR",617),("15:00:00","REGULAR",665)])]
    def run_rows(self):
        return reconstruct(self.rows,"TEST","2026-04-29",True,True)
    def test_scopes(self):
        r=self.run_rows()
        self.assertEqual(r["regular"]["low"],"617")
        self.assertEqual(r["preopen_and_regular"]["low"],"605")
        self.assertIsNone(r["official_close"])
        self.assertFalse(r["promotion_allowed"])
    def test_incomplete(self):
        with self.assertRaises(ValueError): reconstruct(self.rows,"TEST","2026-04-29")
    def test_unverified_order(self):
        with self.assertRaises(ValueError): reconstruct(self.rows,"TEST","2026-04-29",True)
    def test_duplicate(self):
        self.rows.append(self.rows[0])
        with self.assertRaises(ValueError): self.run_rows()
    def test_order_not_trade(self):
        self.rows[0]["event_type"]="ORDER"
        with self.assertRaises(ValueError): self.run_rows()
    def test_arithmetic(self):
        self.rows[0]["amount"]="0"
        with self.assertRaises(ValueError): self.run_rows()
    def test_unknown_session(self):
        self.rows[0]["session"]="UNKNOWN"
        with self.assertRaises(ValueError): self.run_rows()
    def test_tied_prices(self):
        self.rows[1]["timestamp"]=self.rows[0]["timestamp"]
        with self.assertRaises(ValueError): self.run_rows()
