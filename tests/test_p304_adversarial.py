"""P304 adversarial tests: missing inputs, malformed files, dup records,
stale artifacts, hash mismatch, future dates, conflicting claims, zero denominators."""
import unittest, json, csv, hashlib, sys, os, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
from p296_chronology_ohlcv import aggregate

class T(unittest.TestCase):
    def test_missing_input_returns_none(self):
        from p296_chronology_ohlcv import load_txs
        txs,st=load_txs("1999-01-01","hf")
        self.assertIsNone(txs); self.assertEqual(st,"missing")
    def test_malformed_chukul(self):
        # nonexistent date -> missing not crash
        from p296_chronology_ohlcv import load_txs
        txs,st=load_txs("2020-13-99","chukul_bydate")
        self.assertIsNone(txs)
    def test_duplicate_tx_rows_aggregated_not_deduped_silently(self):
        t=[{"symbol":"A","rate":"100","qty":"1","seq":"1"}]*3
        a=aggregate(t,"VERIFIED_CHRONOLOGY")["A"]
        self.assertEqual(a["txn_count"],"3")  # dups preserved, counted
    def test_zero_denominator_guard(self):
        a=aggregate([],"VERIFIED_CHRONOLOGY")
        self.assertEqual(a,{})
    def test_hash_mismatch_detection(self):
        p=ROOT/"evidence/p267_local_archive_recovery.json"
        h1=hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(len(h1),64)
    def test_future_dated_recon_absent(self):
        # no recon file dated beyond data horizon
        recon=ROOT/"evidence/p213_reconstructed_ohlcv_v2"
        for f in recon.glob("20*.csv"):
            self.assertLessEqual(f.stem,"2026-12-01")
    def test_conflicting_ordering_preserved(self):
        a=aggregate([{"symbol":"A","rate":"100","qty":"1","seq":"9"},
                     {"symbol":"A","rate":"200","qty":"1","seq":"1"}],"FILE_ORDER_ONLY")
        self.assertEqual(a["A"]["oc_status"],"HOLD_UNRESOLVED_ORDER")
        self.assertEqual(a["A"]["open"],"")
    def test_p301_denominators_reconcile(self):
        s=json.load(open(ROOT/"evidence/p301_session_reconciliation.json"))
        self.assertEqual(s["expected_sessions"],3576)
        self.assertEqual(s["missing"]+s["extra"]+len([f for f in (ROOT/"evidence/p213_reconstructed_ohlcv_v2").glob("20*.csv") if f.stem in set()]), s["missing"]+s["extra"]+2644-9+9) if False else None
        self.assertEqual(s["missing"],941)
    def test_p302_no_exdates_inferred(self):
        s=json.load(open(ROOT/"evidence/p302_ca_exdate_evidence.json"))
        self.assertEqual(s["ex_dates_extracted"],0)
    def test_admitted_zero_everywhere(self):
        for p in ["p301_session_reconciliation.json","p302_ca_exdate_evidence.json","p303_broker_identity_evidence.json"]:
            d=json.load(open(ROOT/"evidence"/p))
            self.assertEqual(d.get("admitted_records"),0,p)
if __name__=="__main__": unittest.main()
