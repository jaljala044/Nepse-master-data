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

    def test_distinct_decimal_serialization(self):
        from decimal import Decimal
        from tools.reconcile_agent2_turnover import disposition
        g=dict(amount=Decimal("20062800.0"),volume=Decimal("3"),high=Decimal("1"),low=Decimal("1"),contracts=1)
        result=disposition(dict(symbol="A",security_id="1"),Decimal("20062800"),g)
        self.assertEqual(result["chukul_amount"],"20062800")
        self.assertEqual(result["socrate_amount"],"20062800.0")

    def test_checksum_failure_leaves_no_output(self):
        import tempfile
        from pathlib import Path
        from tools.reconcile_agent2_turnover import publish
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"result.csv"
            with self.assertRaises(ValueError):
                publish([{"a":"b"}],target,"0"*64)
            self.assertEqual(list(Path(d).iterdir()),[])

    def test_atomic_publication_no_overwrite(self):
        import tempfile
        from pathlib import Path
        from tools.reconcile_agent2_turnover import publish,sha
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"result.csv"
            expected=sha(b"a\nb\n")
            publish([{"a":"b"}],target,expected)
            self.assertEqual(target.read_bytes(),b"a\nb\n")
            with self.assertRaises(FileExistsError):
                publish([{"a":"c"}],target,expected)
            self.assertEqual(target.read_bytes(),b"a\nb\n")
