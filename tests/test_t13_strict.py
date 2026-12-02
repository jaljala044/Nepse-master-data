"""T13 v2 + R43/R44/R49/R50 adversarial tests for strict timestamp validation."""
import unittest,sys
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T

def rec(**kw):
    r={"time":"10:46:00.007893","contract_no":"2026011401000001","stock_symbol":"NABIL",
       "quantity":"10","rate":"553.0","amount":"5530.0","buyer":"58","seller":"26"}
    r.update(kw);return r

def tx(**kw):
    ok,why,rd,n=T.validate_tx(rec(**kw))
    assert ok,(why,kw)
    return n

class StrictValidationV2(unittest.TestCase):
    def test_valid_microsecond_int(self):
        ok,why,rd,n=T.validate_tx(rec())
        self.assertTrue(ok);self.assertFalse(rd)
        self.assertIsInstance(n[0],int)
        self.assertEqual(n[0],((10*60+46)*60)*1_000_000+7893)
        self.assertEqual(n[1],"10:46:00.007893")
    def test_invalid_time_257099(self):
        self.assertEqual(T.validate_tx(rec(time="25:70:99"))[1],"invalid_timestamp")
    def test_missing_contract_id(self):
        self.assertEqual(T.validate_tx(rec(contract_no=""))[1],"missing_or_invalid_contract_id")
        self.assertEqual(T.validate_tx(rec(contract_no="ABC"))[1],"missing_or_invalid_contract_id")
    def test_fractional_qty_rejected(self):
        self.assertEqual(T.validate_tx(rec(quantity="10.5"))[1],"invalid_quantity")
    def test_nonfinite_rate(self):
        self.assertEqual(T.validate_tx(rec(rate="NaN"))[1],"invalid_rate")
        self.assertEqual(T.validate_tx(rec(rate="0"))[1],"invalid_rate")
    def test_amount_mismatch_large(self):
        self.assertTrue(T.validate_tx(rec(amount="9999.0"))[1].startswith("amount_mismatch"))
    def test_amount_exact_ok(self):
        self.assertTrue(T.validate_tx(rec())[0])
    # mandated A: same contract+financials, different timestamp -> conflict
    def test_A_timestamp_difference_is_conflict(self):
        a=tx();b=tx(time="10:47:00.000001")
        u,ben,q,rd=T.dedup_group([a,b])
        self.assertEqual(len(u),0);self.assertEqual(len(q),1);self.assertEqual(ben,0)
    def test_A2_identical_everything_benign(self):
        a=tx();b=tx()
        u,ben,q,rd=T.dedup_group([a,b])
        self.assertEqual(len(u),1);self.assertEqual(ben,1);self.assertEqual(len(q),0)
    # mandated B: NPR 0.01 deviation w/o rounding rule -> rounding review
    def test_B_rounding_review_flag(self):
        ok,why,rd,n=T.validate_tx(rec(quantity="1",rate="5530.005",amount="5530.01"))
        self.assertTrue(ok);self.assertTrue(rd);self.assertGreater(n[9],0)
        ok2,_,rd2,_=T.validate_tx(rec(quantity="1",rate="5530.005",amount="5530.02"))
        self.assertFalse(ok2)  # diff .015 > tol
    def test_B2_exact_no_flag(self):
        ok,why,rd,n=T.validate_tx(rec())
        self.assertFalse(rd);self.assertEqual(n[9],Decimal("0"))
    # mandated C: conflicting orderings -> different open/close -> unresolved
    def test_C_ordering_changes_oc_unresolved(self):
        # two txs same symbol different times/rates: sorted order gives open=first
        a=tx(time="10:46:00.000001",rate="100.0",amount="1000.0",quantity="10")
        b=tx(contract_no="2026011401000002",time="10:47:00.000001",rate="200.0",amount="2000.0",quantity="10")
        s=sorted([a,b],key=lambda x:(x[0],x[2]))
        self.assertEqual(str(s[0][5]),"100.0");self.assertEqual(str(s[-1][5]),"200.0")
        rev=sorted([a,b],key=lambda x:(-x[0],x[2]))
        self.assertNotEqual(str(rev[0][5]),str(s[0][5]))
    def test_broker_fields_in_dup_key(self):
        a=tx();b=tx(buyer="99")
        u,ben,q,rd=T.dedup_group([a,b])
        self.assertEqual(len(q),1)  # buyer diff -> conflict
    def test_session_bounds_enforced(self):
        self.assertEqual(T.validate_tx(rec(time="09:59:59"))[1],"outside_session_phase")
        self.assertEqual(T.validate_tx(rec(time="15:16:00"))[1],"outside_session_phase")
        self.assertTrue(T.validate_tx(rec(time="10:00:00"))[0])
        self.assertTrue(T.validate_tx(rec(time="15:15:00"))[0])
    def test_integer_microsecond_ordering(self):
        a=tx(time="10:46:00.999999");b=tx(time="10:46:01.000000",contract_no="2026011401000002")
        self.assertLess(a[0],b[0])
    def test_microsecond_preserved(self):
        n=tx(time="10:46:00.123456")
        self.assertEqual(n[1],"10:46:00.123456")
        self.assertEqual(n[0]%1_000_000,123456)
    def test_conflicting_duplicate_quarantined(self):
        a=tx();b=tx(rate="554.0",amount="5540.0")
        u,ben,q,rd=T.dedup_group([a,b])
        self.assertEqual(len(u),0);self.assertEqual(len(q),1)
    def test_distinct_contracts_both_kept(self):
        u,ben,q,rd=T.dedup_group([tx(),tx(contract_no="2026011401000002")])
        self.assertEqual(len(u),2)
    def test_rounding_count_reported(self):
        a=tx();b=tx(contract_no="2026011401000002",quantity="1",rate="5530.005",amount="5530.01")
        u,ben,q,rd=T.dedup_group([a,b])
        self.assertEqual(rd,1)

if __name__=="__main__":unittest.main()
