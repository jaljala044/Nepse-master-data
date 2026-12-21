"""T09: regression tests — contradictory semantics, count drift, checkpoint mutation, incremental."""
import unittest,sys,json,csv,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import p311_integrated_ohlcv as P311
import p306_chronology_verify as P306

class ContradictorySemantics(unittest.TestCase):
    def test_chukul_id_not_execution_order(self):
        tx,cls=P306.classify_chukul("2024-08-05")
        self.assertNotEqual(cls,"VERIFIED_CHRONOLOGY")
    def test_kaggle_transact_no_distinct_scheme(self):
        # kaggle uses Transact.No not chukul id — different provider semantics
        tx,cls=P306.classify_kaggle("2015-02-18")
        if cls=="missing":
            self.skipTest("kaggle source for 2015-02-18 not staged locally")
        self.assertEqual(cls,"FILE_ORDER_ONLY")
    def test_hf_never_verified(self):
        tx,cls=P306.classify_hf("2024-08-05")
        self.assertNotEqual(cls,"VERIFIED_CHRONOLOGY")

class CountConsistency(unittest.TestCase):
    def test_emitted_reconciles(self):
        s=json.load(open(ROOT/"evidence/p311_integrated_ohlcv_summary.json"))
        self.assertEqual(s["stats"]["oc_ineligible"],561265)
    def test_t02_ledger_172(self):
        rows=list(csv.DictReader(open(ROOT/"evidence/t02_closing_candidates_ledger.csv")))
        self.assertEqual(len(rows),172)
        self.assertTrue(all(r["acceptance_decision"]=="HOLD_PENDING_INDEPENDENT_REVIEW" for r in rows))

class CheckpointMutation(unittest.TestCase):
    def test_cls_sha_pinned(self):
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        actual=hashlib.sha256((ROOT/"evidence/p306_chronology_classification.csv").read_bytes()).hexdigest()
        self.assertEqual(ck["cls_sha256"],actual)
    def test_input_hashes_present(self):
        ck=json.loads((ROOT/"evidence/p311_chronology_ohlcv/_checkpoint.json").read_text())
        self.assertGreater(len(ck.get("input_hashes",{})),2000)

class Incremental(unittest.TestCase):
    def test_no_future_dates(self):
        for f in (ROOT/"evidence/p311_chronology_ohlcv").glob("20*.csv"):
            self.assertLessEqual(f.stem,"2026-12-01")
    def test_oc_never_for_unresolved(self):
        a=P311.aggregate([{"symbol":"A","rate":"100","qty":"1"}],"REVERSE_FILE_ORDER")["A"]
        self.assertEqual(a["open"],""); self.assertEqual(a["oc_status"],"HOLD_UNRESOLVED_ORDER")
    def test_admitted_zero(self):
        for p in (ROOT/"evidence").glob("t0*.json"):
            d=json.loads(p.read_text())
            if "admitted_records" in d: self.assertEqual(d["admitted_records"],0,p.name)
if __name__=="__main__": unittest.main()
