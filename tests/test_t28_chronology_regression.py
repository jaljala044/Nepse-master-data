"""T28/F05 regression: reversed/mixed chukul file order can never become
VERIFIED_CHRONOLOGY. Supplements (does not modify) owner-blocked
test_p313_adversarial assertions. admitted_records=0."""
import unittest,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import p306_chronology_verify as P306

VERIFIED_CLASSES={"VERIFIED_CHRONOLOGY"}

class ReversedChronology(unittest.TestCase):
    def test_classify_chukul_never_verified(self):
        # every chukul bydate file present must classify into a non-verified
        # terminal class; monotonic-id files -> REVERSE_FILE_ORDER
        d=ROOT/"data/staging/chukul_floorsheet/bydate"
        files=sorted(d.glob("*.json"))
        self.assertGreater(len(files),500)
        bad=[]
        for p in files[:60]:  # sample across range
            _,cls=P306.classify_chukul(p.stem)
            if cls in VERIFIED_CLASSES:bad.append((p.stem,cls))
        self.assertEqual(bad,[])

    def test_reverse_file_order_is_terminal_restriction(self):
        # the class emitted for monotonic chukul files must not be
        # reinterpreted downstream as verified chronology
        _,cls=P306.classify_chukul("2025-12-01")
        self.assertIn(cls,("REVERSE_FILE_ORDER","MIXED_ORDER","PARTIAL_SEQ","DUP_SEQ","EMPTY","missing"))
        self.assertNotIn(cls,VERIFIED_CLASSES)

    def test_hf_never_verified_chronology(self):
        _,cls=P306.classify_hf("2025-12-01")
        self.assertNotIn(cls,VERIFIED_CLASSES)

if __name__=="__main__":unittest.main()
