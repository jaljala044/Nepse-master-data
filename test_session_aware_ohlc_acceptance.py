import unittest
from session_aware_ohlc_acceptance import validate_session_candle as v

class SessionAwareAcceptanceTests(unittest.TestCase):
    def test_no_match_fallback(self):
        r=v("605","665","617","665","NO_MATCH","605")
        self.assertTrue(r["rule_compatible"])
        self.assertFalse(r["accepted"])
        self.assertFalse(r["open_is_executed_trade"])
    def test_ato_execution(self):
        r=v("617","665","617","665","EXECUTED")
        self.assertTrue(r["rule_compatible"])
        self.assertFalse(r["accepted"])
    def test_unknown_outside_range_held(self):
        self.assertEqual(v("605","665","617","665","UNKNOWN")["status"],"HOLD")
    def test_inverted_range_held(self):
        self.assertFalse(v("100","99","100","102","NO_MATCH","100")["rule_compatible"])
    def test_close_outside_held(self):
        self.assertFalse(v("605","665","617","700","NO_MATCH","605")["rule_compatible"])
    def test_zero_open_held(self):
        self.assertFalse(v("0","665","617","665","NO_MATCH","0")["rule_compatible"])
    def test_unknown_status_rejected(self):
        with self.assertRaises(ValueError): v("605","665","617","665","MAYBE")
    def test_previous_close_required(self):
        self.assertFalse(v("605","665","617","665","NO_MATCH")["rule_compatible"])
    def test_previous_close_mismatch(self):
        self.assertFalse(v("605","665","617","665","NO_MATCH","606")["rule_compatible"])
    def test_never_release(self):
        for status in ("NO_MATCH","EXECUTED","UNKNOWN"):
            self.assertFalse(v("617","665","617","665",status,"617")["release_allowed"])
