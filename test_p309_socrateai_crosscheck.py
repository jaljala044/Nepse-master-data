import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"tools"))
from p309_socrateai_crosscheck import validate
class TestP309SocrateAICrosscheck(unittest.TestCase):
    def test_crosscheck_manifest_is_consistent_and_fail_closed(self):
        r=validate()
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r["source_files"],9)
        self.assertEqual(r["candidate_fields"],16)
        self.assertEqual(r["proposal_mismatches"],10)
        self.assertEqual(r["admitted_records"],0)
if __name__=="__main__":unittest.main()
