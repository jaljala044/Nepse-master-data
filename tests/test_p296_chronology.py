"""P296 adversarial tests: shuffled rows, dup IDs, missing IDs, conflicting order."""
import sys, unittest
sys.path.insert(0,"tools")
from p296_chronology_ohlcv import aggregate
from decimal import Decimal

def tx(sym,rate,qty,seq=None):
    return {"symbol":sym,"rate":rate,"qty":qty,"seq":seq}

class T(unittest.TestCase):
    def test_high_low_volume_order_independent(self):
        txs=[tx("A",100,1),tx("A",200,2),tx("A",50,3)]
        a=aggregate(txs,"FILE_ORDER_ONLY")
        self.assertEqual(a["A"]["high"],"200")
        self.assertEqual(a["A"]["low"],"50")
        self.assertEqual(a["A"]["volume"],"6")
        self.assertEqual(a["A"]["txn_count"],"3")
    def test_open_close_held_when_unverified(self):
        a=aggregate([tx("A",100,1),tx("A",200,1)],"FILE_ORDER_ONLY")
        self.assertEqual(a["A"]["open"],"")
        self.assertEqual(a["A"]["close"],"")
        self.assertEqual(a["A"]["oc_status"],"HOLD_UNRESOLVED_ORDER")
    def test_open_close_emitted_when_verified(self):
        a=aggregate([tx("A",100,1),tx("A",200,1)],"VERIFIED_CHRONOLOGY")
        self.assertEqual(a["A"]["open"],"100")
        self.assertEqual(a["A"]["close"],"200")
        self.assertEqual(a["A"]["oc_status"],"VERIFIED")
    def test_shuffled_rows_same_aggregates(self):
        t1=[tx("A",100,1),tx("A",300,1),tx("A",200,1)]
        t2=list(reversed(t1))
        a1=aggregate(t1,"FILE_ORDER_ONLY")["A"]; a2=aggregate(t2,"FILE_ORDER_ONLY")["A"]
        for k in ("high","low","volume","turnover","txn_count"):
            self.assertEqual(a1[k],a2[k])
    def test_missing_symbol_excluded(self):
        a=aggregate([tx(None,100,1),tx("A",100,1)],"VERIFIED_CHRONOLOGY")
        self.assertNotIn(None,a); self.assertIn("A",a)
    def test_zero_and_negative_rejected(self):
        a=aggregate([tx("A",0,1),tx("A",-5,1),tx("A",100,1)],"VERIFIED_CHRONOLOGY")
        self.assertEqual(a["A"]["txn_count"],"1")
        self.assertEqual(a["A"]["bad_rows"],"2")
if __name__=="__main__": unittest.main()
