import csv, json, unittest, os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
class T(unittest.TestCase):
    def test_13_dates(self):
        rows=list(csv.DictReader(open(f"{ROOT}/evidence/p267_gap_ledger.csv")))
        self.assertEqual(len(rows),13)
    def test_dispositions_valid(self):
        ok={"RECOVERED","PARTIAL","NOT_FOUND","CALENDAR_CONFLICT","NO_TRADE_SUPPORTED","QUARANTINE"}
        for r in csv.DictReader(open(f"{ROOT}/evidence/p267_gap_ledger.csv")):
            self.assertIn(r["disposition"],ok)
    def test_recovered_have_recon(self):
        for r in csv.DictReader(open(f"{ROOT}/evidence/p267_gap_ledger.csv")):
            if r["disposition"]=="RECOVERED":
                self.assertTrue(os.path.exists(f"{ROOT}/evidence/p213_reconstructed_ohlcv_v2/{r['gap_date']}.csv"))
    def test_admitted_zero(self):
        d=json.load(open(f"{ROOT}/evidence/p267_local_archive_recovery.json"))
        self.assertEqual(d["admitted_records"],0)
if __name__=="__main__": unittest.main()
