"""T12: timestamp-candidate integrity tests."""
import unittest,sys,csv,json,gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
class TimestampCandidates(unittest.TestCase):
    def test_verified_dates_count(self):
        m=json.load(open(ROOT/"evidence/t06_intraday_manifest.json"))
        self.assertEqual(len(m["summary"]["verified_timestamp_dates"]),168)
    def test_classification_extension(self):
        rows=list(csv.DictReader(open(ROOT/"evidence/t05_chronology_classification_v2.csv")))
        self.assertEqual(len(rows),207)
        self.assertTrue(all(r["class"]=="VERIFIED_TIMESTAMP_CHRONOLOGY" for r in rows))
    def test_promotion_candidates_fields(self):
        n=0
        with gzip.open(ROOT/"evidence/t05_oc_promotion_candidates.csv.gz","rt") as f:
            for r in csv.DictReader(f):
                n+=1
                self.assertEqual(r["chronology"],"VERIFIED_TIMESTAMP_CHRONOLOGY")
                self.assertTrue(r["open"] and r["close"])
        self.assertEqual(n,70886)
    def test_conservation_clean(self):
        d=json.load(open(ROOT/"evidence/t04_interval_conservation.json"))
        self.assertEqual(d["violations"],0)
    def test_june26_reconciliation(self):
        rows=list(csv.DictReader(open(ROOT/"evidence/t03_2026_06_26_reconciliation.csv")))
        self.assertEqual(len(rows),359)
        self.assertTrue(all(r["decision"] in ("FULL_MATCH","PARTIAL_MATCH") for r in rows))
    def test_no_timestamp_fabrication(self):
        # every verified file has real sha + match rates >=0.95
        m=json.load(open(ROOT/"evidence/t06_intraday_manifest.json"))
        for x in m["files"]:
            if x["classification"]=="VERIFIED_TIMESTAMP_CHRONOLOGY":
                self.assertGreaterEqual(x["open_match_rate"],0.95)
                self.assertGreaterEqual(x["close_match_rate"],0.95)
                self.assertTrue(x["source_sha256"])
    def test_admitted_zero(self):
        for p in ["t10_scanner_contract.json","t11_backtest_contract.json","t12_review_handoff.json","t08_hardened_manifest.json"]:
            self.assertEqual(json.load(open(ROOT/"evidence"/p))["admitted_records"],0,p)
if __name__=="__main__":unittest.main()
