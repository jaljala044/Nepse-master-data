import unittest
from session_aware_ohlc_acceptance import validate_session_candle

class SessionAwareAcceptanceTests(unittest.TestCase):
    def test_no_match_fallback(self):
        r=validate_session_candle("605","665","617","665","NO_MATCH")
        self.assertTrue(r["accepted"])
        self.assertFalse(r["open_is_executed_trade"])
    def test_ato_execution(self):
        r=validate_session_candle("617","665","617","665","EXECUTED")
        self.assertTrue(r["accepted"])
        self.assertTrue(r["open_is_executed_trade"])
    def test_unknown_outside_range_held(self):
        self.assertEqual(validate_session_candle("605","665","617","665","UNKNOWN")["status"],"HOLD")
    def test_inverted_range_held(self):
        self.assertFalse(validate_session_candle("100","99","100","102","NO_MATCH")["accepted"])
    def test_close_outside_held(self):
        self.assertFalse(validate_session_candle("605","665","617","700","NO_MATCH")["accepted"])
    def test_zero_open_held(self):
        self.assertFalse(validate_session_candle("0","665","617","665","NO_MATCH")["accepted"])
    def test_unknown_status_rejected(self):
        with self.assertRaises(ValueError): validate_session_candle("605","665","617","665","MAYBE")
