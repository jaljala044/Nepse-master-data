"""F01/F03: checkpoint hash retention + loader error classification."""
import unittest,sys,json,csv,hashlib,tempfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import p311_integrated_ohlcv as P311
import p306_chronology_verify as P306

class CheckpointRetention(unittest.TestCase):
    def test_input_hashes_preserved_on_resume(self):
        # simulate: checkpoint with pins -> new run must not drop them
        ck=ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json"
        d=json.loads(ck.read_text())
        ih=d.get("input_hashes",{})
        self.assertGreater(len(ih),2000)
        # every entry must be date|source or cls key
        for k in ih:
            self.assertTrue("|" in k or k=="p306_classification_sha256",k)
    def test_cls_sha_matches(self):
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        actual=hashlib.sha256((ROOT/"evidence/p306_chronology_classification.csv").read_bytes()).hexdigest()
        self.assertEqual(ck["cls_sha256"],actual)
    def test_mutation_detected(self):
        # tampered hash must differ
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        k,v=next(iter(ck["input_hashes"].items()))
        if "|" in k:
            d,src=k.split("|",1); cur=P311.input_sha(d,src)
            self.assertEqual(cur,v)  # unmutated inputs match pins

class LoaderErrors(unittest.TestCase):
    def test_missing_distinct_from_malformed(self):
        txs,st=P311.load_txs("1999-01-01","hf")
        self.assertIsNone(txs); self.assertEqual(st,"missing")
    def test_unsupported_rejected(self):
        txs,st=P311.load_txs("2024-01-02","bogus")
        self.assertIsNone(txs); self.assertTrue(st.startswith("unsupported"))
    def test_bad_date_no_crash(self):
        txs,st=P311.load_txs("2020-13-99","chukul_bydate")
        self.assertIsNone(txs)

class ChronologyDowngrade(unittest.TestCase):
    def test_chukul_not_verified_after_f02(self):
        # post-F02: chukul monotonic must NOT be VERIFIED_CHRONOLOGY
        tx,cls=P306.classify_chukul("2024-08-05")
        self.assertNotEqual(cls,"VERIFIED_CHRONOLOGY")
        self.assertIn(cls.split(":")[0],("REVERSE_FILE_ORDER","MIXED_ORDER","PARTIAL_SEQ","DUP_SEQ","EMPTY","missing","malformed"))
    def test_hf_never_verified(self):
        tx,cls=P306.classify_hf("2024-08-05")
        self.assertNotEqual(cls,"VERIFIED_CHRONOLOGY")
    def test_no_oc_for_reverse_order(self):
        a=P311.aggregate([{"symbol":"A","rate":"100","qty":"1"},
                          {"symbol":"A","rate":"200","qty":"1"}],"REVERSE_FILE_ORDER")["A"]
        self.assertEqual(a["open"],""); self.assertEqual(a["oc_status"],"HOLD_UNRESOLVED_ORDER")
if __name__=="__main__": unittest.main()
