import unittest
from nepse_ato_semantics import classify_open

class AtoTests(unittest.TestCase):
    def test_no_match_previous_close(self):
        r=classify_open("605","605","665","617","665","NO_MATCH")
        self.assertEqual(r["classification"],"VALID_NO_ATO_MATCH_FALLBACK_CANDIDATE")
        self.assertTrue(r["ohlc_geometry_exception"])
        self.assertFalse(r["release_allowed"])
    def test_ato_execution(self):
        r=classify_open("617","605","665","617","665","EXECUTED")
        self.assertEqual(r["classification"],"VALID_ATO_OPEN_CANDIDATE")
    def test_unknown_fallback(self):
        self.assertEqual(classify_open("605","605","665","617","665","UNKNOWN")["classification"],"PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED")
    def test_zero_open(self):
        self.assertEqual(classify_open("0","605","665","617","665","UNKNOWN")["classification"],"NONOPEN_OR_RANGE_CONFLICT")
    def test_invalid_range(self):
        self.assertEqual(classify_open("605","605","665","617","700","NO_MATCH")["classification"],"NONOPEN_OR_RANGE_CONFLICT")
    def test_no_false_release(self):
        for status in ("NO_MATCH","EXECUTED","UNKNOWN"):
            self.assertFalse(classify_open("605","605","665","617","665",status)["release_allowed"])
