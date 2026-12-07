import unittest
from tools.reconcile_agent2_turnover import aggregate
class TurnoverTests(unittest.TestCase):
    def row(self):
        return dict(transaction="202607240001",symbol="A",date="2026-07-24",quantity="3",rate="1.1",amount="3.3")
    def test_exact(self):
        self.assertEqual(str(aggregate([self.row()])["A"]["amount"]),"3.3")
    def test_duplicate(self):
        with self.assertRaises(ValueError): aggregate([self.row(),self.row()])
    def test_bad_amount(self):
        with self.assertRaises(ValueError): aggregate([dict(self.row(),amount="3.31")])
    def test_nonfinite(self):
        with self.assertRaises(ValueError): aggregate([dict(self.row(),rate="NaN")])
    def test_wrong_date(self):
        with self.assertRaises(ValueError): aggregate([dict(self.row(),date="2026-07-23")])
    def test_fractional_quantity(self):
        with self.assertRaises(ValueError): aggregate([dict(self.row(),quantity="1.5",amount="1.65")])
