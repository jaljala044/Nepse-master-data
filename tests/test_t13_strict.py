"""T01 adversarial tests for strict timestamp validation."""
import unittest,sys
from decimal import Decimal
ROOT=__import__('pathlib').Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T

def rec(**kw):
    r={"time":"10:46:00.007893","contract_no":"2026011401000001","stock_symbol":"NABIL",
       "quantity":"10","rate":"553.0","amount":"5530.0"}
    r.update(kw);return r
class StrictValidation(unittest.TestCase):
    def test_valid_microsecond(self):
        ok,why,n=T.validate_tx(rec())
        self.assertTrue(ok);self.assertAlmostEqual(n[0],10*3600+46*60+0.007893,places=4)
    def test_invalid_time_257099(self):
        self.assertFalse(T.validate_tx(rec(time="25:70:99"))[0])
    def test_invalid_time_246099(self):
        self.assertFalse(T.validate_tx(rec(time="24:60:99"))[0])
    def test_missing_contract_id(self):
        self.assertEqual(T.validate_tx(rec(contract_no=""))[1],"missing_or_invalid_contract_id")
        self.assertEqual(T.validate_tx(rec(contract_no=None))[1],"missing_or_invalid_contract_id")
        self.assertEqual(T.validate_tx(rec(contract_no="ABC"))[1],"missing_or_invalid_contract_id")
    def test_fractional_qty_rejected(self):
        self.assertEqual(T.validate_tx(rec(quantity="10.5"))[1],"invalid_quantity")
    def test_zero_negative_qty(self):
        self.assertEqual(T.validate_tx(rec(quantity="0"))[1],"invalid_quantity")
        self.assertEqual(T.validate_tx(rec(quantity="-5"))[1],"invalid_quantity")
    def test_nonfinite_rate(self):
        self.assertEqual(T.validate_tx(rec(rate="NaN"))[1],"invalid_rate")
        self.assertEqual(T.validate_tx(rec(rate="0"))[1],"invalid_rate")
    def test_amount_mismatch(self):
        self.assertTrue(T.validate_tx(rec(amount="9999.0"))[1].startswith("amount_mismatch"))
    def test_amount_exact_ok(self):
        self.assertTrue(T.validate_tx(rec())[0])
    def test_amount_rounding_tolerance(self):
        # rate*qty=5530.005 -> amount 5530.01 diff .005 ok
        self.assertTrue(T.validate_tx(rec(quantity="1",rate="5530.005",amount="5530.01"))[0])
    def test_duplicate_identical_benign(self):
        tx=[T.validate_tx(rec())[2],T.validate_tx(rec())[2]]
        u,b,q=T.dedup_group(tx)
        self.assertEqual(len(u),1);self.assertEqual(b,1);self.assertEqual(len(q),0)
    def test_conflicting_duplicate_quarantined(self):
        tx=[T.validate_tx(rec())[2],T.validate_tx(rec(rate="554.0",amount="5540.0"))[2]]
        u,b,q=T.dedup_group(tx)
        self.assertEqual(len(u),0);self.assertEqual(len(q),1)
        self.assertEqual(q[0]["contract_id"],"2026011401000001")
    def test_distinct_contracts_both_kept(self):
        tx=[T.validate_tx(rec())[2],T.validate_tx(rec(contract_no="2026011401000002"))[2]]
        u,b,q=T.dedup_group(tx)
        self.assertEqual(len(u),2)
    def test_microsecond_preserved(self):
        n=T.validate_tx(rec(time="10:46:00.123456"))[2]
        self.assertEqual(n[1],"10:46:00.123456")
        self.assertAlmostEqual(n[0]- (10*3600+46*60),0.123456,places=5)
    def test_empty_time_rejected(self):
        self.assertFalse(T.validate_tx(rec(time=""))[0])
    def test_iso_with_T_rejected_for_hf(self):
        # hf expects HH:MM:SS; ISO datetime handled by source adapter
        self.assertFalse(T.validate_tx(rec(time="2026-01-14T10:46:00"))[0])
if __name__=="__main__":unittest.main()
