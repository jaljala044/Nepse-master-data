import unittest
from tools.reconcile_agent2_ohlcv import compare
class OHLCVTests(unittest.TestCase):
    def candidate(self):
        return dict(symbol="A",security_id="1",trade_date="2026-07-24",volume="10",high="5",low="4",action="HOLD",eligible="false")
    def bar(self):
        return dict(self.candidate(),open="4",close="5",source_id="x",provenance_ref="y",price_basis="raw",tier="review")
    def test_agreement_no_chronology(self):
        r=compare([self.candidate()],{"verified":[self.bar()]})[0]
        self.assertEqual(r["disposition"],"VOLUME_RANGE_AGREEMENT_REVIEW")
        self.assertEqual(r["open_close_authentication"],"UNVERIFIED_NO_CHRONOLOGY")
        self.assertEqual(r["eligible"],"false")
    def test_missing(self):
        self.assertEqual(compare([self.candidate()],{})[0]["disposition"],"NO_EXACT_KEY")
    def test_identity_conflict(self):
        self.assertEqual(compare([self.candidate()],{"partial":[dict(self.bar(),security_id="2")]})[0]["disposition"],"IDENTITY_CONFLICT")
    def test_layer_conflict(self):
        self.assertEqual(compare([self.candidate()],{"verified":[self.bar()],"quarantine":[dict(self.bar(),close="4") ]})[0]["disposition"],"LAYER_VALUE_CONFLICT")
    def test_volume_mismatch(self):
        self.assertEqual(compare([self.candidate()],{"verified":[dict(self.bar(),volume="11")]})[0]["disposition"],"VOLUME_OR_RANGE_MISMATCH")
    def test_incomplete(self):
        self.assertEqual(compare([self.candidate()],{"verified":[dict(self.bar(),volume="")]})[0]["disposition"],"INCOMPLETE_OHLCV")
    def test_duplicate(self):
        with self.assertRaises(ValueError): compare([self.candidate(),self.candidate()],{})
