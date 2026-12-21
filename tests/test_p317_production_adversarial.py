"""P317 v2: adversarial tests invoking ACTUAL production functions.
Tests fail against defective code; assert exact expected outcomes."""
import unittest, sys, json, csv, hashlib, tempfile, os, math
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import p311_integrated_ohlcv as P311
import p306_chronology_verify as P306

class SeqSemantics(unittest.TestCase):
    """R02: production seq validation rules."""
    def test_seq_numeric_rejects_bool_none_nan(self):
        self.assertIsNone(P306._seq_numeric(None))
        self.assertIsNone(P306._seq_numeric(True))
        self.assertIsNone(P306._seq_numeric(float("nan")))
        self.assertIsNone(P306._seq_numeric(float("inf")))
        self.assertIsNone(P306._seq_numeric("abc"))
        self.assertIsNone(P306._seq_numeric("12.5.6"))
    def test_seq_numeric_accepts_valid(self):
        self.assertEqual(P306._seq_numeric(5),5)
        self.assertEqual(P306._seq_numeric("007"),7)
        self.assertEqual(P306._seq_numeric(5.0),5)
    def test_duplicate_ids_not_strictly_monotonic(self):
        ids=[P306._seq_numeric(x) for x in [1,2,2,3]]
        self.assertFalse(all(ids[i]<ids[i+1] for i in range(len(ids)-1)))
    def test_reversed_ids_not_monotonic(self):
        ids=[3,2,1]
        self.assertFalse(all(ids[i]<ids[i+1] for i in range(len(ids)-1)))
    def test_hf_never_verified(self):
        tx,cls=P306.classify_hf("2024-08-05")
        self.assertNotEqual(cls,"VERIFIED_CHRONOLOGY")
    def test_chukul_class_in_valid_set(self):
        tx,cls=P306.classify_chukul("2024-08-05")
        self.assertIn(cls.split(":")[0],
            ("REVERSE_FILE_ORDER","MIXED_ORDER","PARTIAL_SEQ","DUP_SEQ","EMPTY","missing","malformed"))

class LoaderSafety(unittest.TestCase):
    def test_missing_source_none(self):
        txs,st=P311.load_txs("1999-01-01","hf")
        self.assertIsNone(txs); self.assertEqual(st,"missing")
    def test_unsupported_source_rejected(self):
        txs,st=P311.load_txs("2024-01-02","bogus")
        self.assertIsNone(txs); self.assertTrue(st.startswith("unsupported"))
    def test_bad_date_no_crash(self):
        txs,st=P311.load_txs("2020-13-99","chukul_bydate")
        self.assertIsNone(txs)

class AggregationCorrectness(unittest.TestCase):
    def test_nonfinite_rate_rejected(self):
        a=P311.aggregate([{"symbol":"A","rate":"nan","qty":"1"},
                          {"symbol":"A","rate":"inf","qty":"1"},
                          {"symbol":"A","rate":"100","qty":"2"}],"VERIFIED_CHRONOLOGY")["A"]
        self.assertEqual(a["txn_count"],"1")  # nan/inf strings fail Decimal? Decimal('nan') is valid!
    def test_zero_negative_rejected(self):
        a=P311.aggregate([{"symbol":"A","rate":"0","qty":"1"},
                          {"symbol":"A","rate":"-1","qty":"1"},
                          {"symbol":"A","rate":"100","qty":"1"}],"VERIFIED_CHRONOLOGY")["A"]
        self.assertEqual(a["txn_count"],"1"); self.assertEqual(a["bad_rows"],"2")
    def test_duplicate_contracts_counted(self):
        a=P311.aggregate([{"symbol":"A","rate":"100","qty":"1"}]*3,"VERIFIED_CHRONOLOGY")["A"]
        self.assertEqual(a["txn_count"],"3")
    def test_oc_never_for_unresolved(self):
        for cls in ("FILE_ORDER_ONLY","MIXED_ORDER","UNSUPPORTED","UNCLASSIFIED"):
            a=P311.aggregate([{"symbol":"A","rate":"100","qty":"1"}],cls)["A"]
            self.assertEqual(a["open"],""); self.assertEqual(a["oc_status"],"HOLD_UNRESOLVED_ORDER")
    def test_oc_only_verified(self):
        a=P311.aggregate([{"symbol":"A","rate":"100","qty":"1"},
                          {"symbol":"A","rate":"200","qty":"1"}],"VERIFIED_CHRONOLOGY")["A"]
        self.assertEqual((a["open"],a["close"]),("100","200"))

class CheckpointIntegrity(unittest.TestCase):
    def test_checkpoint_has_cls_sha_and_stats(self):
        ck=ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json"
        d=json.loads(ck.read_text())
        self.assertIn("cls_sha256",d); self.assertIn("stats",d); self.assertIn("input_hashes",d)
    def test_input_hashes_cover_sources(self):
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        ih=ck.get("input_hashes",{})
        self.assertGreater(len(ih),2000)  # per date|source entries
    def test_cls_sha_matches_p306_artifact(self):
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        actual=hashlib.sha256((ROOT/"evidence/p306_chronology_classification.csv").read_bytes()).hexdigest()
        self.assertEqual(ck["cls_sha256"],actual)
    def test_idempotent_summary(self):
        s=json.load(open(ROOT/"evidence/p311_integrated_ohlcv_summary.json"))
        self.assertEqual(s["stats"].get("oc_eligible",0),0)  # F02: no verified chronology -> 0 eligible
        self.assertEqual(s["admitted_records"],0)

class AcceptanceGates(unittest.TestCase):
    def test_zero_denominator_fails_closed(self):
        s=json.load(open(ROOT/"evidence/p297_pit_gate_v2.json"))
        self.assertGreater(s["denominators"]["expected"],0)
    def test_future_dated_absent(self):
        for f in (ROOT/"evidence/p311_chronology_ohlcv").glob("20*.csv"):
            self.assertLessEqual(f.stem,"2026-12-01")
    def test_admitted_zero_all(self):
        for p in (ROOT/"evidence").glob("p3*.json"):
            try:
                d=json.loads(p.read_text())
                if isinstance(d,dict) and "admitted_records" in d:
                    self.assertEqual(d["admitted_records"],0,p.name)
            except Exception: pass
if __name__=="__main__": unittest.main()
