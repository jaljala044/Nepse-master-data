import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"tools"))
from p269_socrateai_ohlcv_candidate_audit import validate
class TestSocrateAICandidates(unittest.TestCase):
    def test_pinned_candidate_ledger(self):
        r=validate()
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r["candidate_files"],5)
        self.assertEqual(r["data_rows"],362)
        self.assertEqual(r["floorsheet_rows_recovered"],0)
        self.assertEqual(r["admitted_records"],0)
if __name__=="__main__":unittest.main()
