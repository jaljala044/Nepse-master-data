import unittest
from tools.reconcile_agent2_identity_exceptions import reconcile, unique
class ReconcileTests(unittest.TestCase):
    def row(self):
        return dict(symbol="A",security_id="1",trade_date="2015-01-01",action="HOLD",eligible="false",publication_authentication="UNVERIFIED")
    def master(self):
        return dict(symbol="A",security_id="1",effective_from="2016-01-01",effective_to="",listing_date="2014-01-01")
    def test_no_backdating(self):
        r=list(reconcile([self.row()],[self.master()],[]))[0]
        self.assertEqual(r["disposition"],"OUTSIDE_OR_UNDEFINED_VALIDITY")
        self.assertEqual(r["eligible"],"false")
    def test_overlap(self):
        m=dict(self.master(),effective_from="2014-01-01")
        self.assertEqual(list(reconcile([self.row()],[m,m],[]))[0]["disposition"],"AMBIGUOUS_OR_OVERLAPPING_INTERVAL")
    def test_duplicate(self):
        with self.assertRaises(ValueError): unique([self.row(),self.row()])
    def test_admission_rejected(self):
        with self.assertRaises(ValueError): list(reconcile([dict(self.row(),eligible="true")],[],[]))
    def test_determinism(self):
        a=self.row()
        b=dict(a,trade_date="2015-01-02")
        self.assertEqual(list(reconcile([a,b],[],[])),list(reconcile([b,a],[],[])))
