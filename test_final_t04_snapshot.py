import unittest
from tools.historical_gap_audit import final_t04_snapshot as t

class FinalT04Tests(unittest.TestCase):
    def test_exact_key(self):
        self.assertEqual(t.key({"symbol":"MPFL","security_id":471,"trade_date":"2017-08-06"}), ("MPFL","471","2017-08-06"))
    def test_duplicate(self):
        r={"symbol":"MPFL","security_id":"471","trade_date":"2017-08-06"}
        with self.assertRaises(ValueError):
            t.index([r,r])
    def test_bad_date(self):
        with self.assertRaises(ValueError):
            t.key({"symbol":"MPFL","security_id":"471","trade_date":"2017-8-6"})
    def test_ragged_csv(self):
        with self.assertRaises(ValueError):
            list(t.rows(b"a,b\\n1\\n".replace(b"\\n", b"\n")))
    def test_hash(self):
        self.assertEqual(t.digest(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

if __name__ == "__main__":
    unittest.main()
