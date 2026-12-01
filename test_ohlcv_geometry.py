import unittest
from decimal import Decimal as D
from tools.diagnose_ohlcv_geometry import hypotheses

class GeometryTests(unittest.TestCase):
    def test_both_hypotheses(self):
        r=hypotheses(D(605),D(665),D(617),D(665),D(605))
        self.assertIn("MIXED_SESSION_SCOPE_CANDIDATE",r)
        self.assertIn("PREVIOUS_CLOSE_SUBSTITUTION_CANDIDATE",r)
    def test_zero_not_auction(self):
        r=hypotheses(D(0),D(307),D(301),D(307),None)
        self.assertIn("NONPOSITIVE_OPEN",r)
        self.assertNotIn("MIXED_SESSION_SCOPE_CANDIDATE",r)
    def test_close_conflict(self):
        self.assertIn("RANGE_OR_CLOSE_CONFLICT",hypotheses(D(10),D(11),D(9),D(12),None))
    def test_valid_gap(self):
        self.assertEqual(hypotheses(D(11),D(12),D(10),D(12),D(9)),[])
