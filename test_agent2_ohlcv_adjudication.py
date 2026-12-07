import unittest
from decimal import Decimal
from tools.adjudicate_agent2_ohlcv import normalize, aggregates, delta

class AdjudicationTests(unittest.TestCase):
    def row(self):
        return dict(transaction="202607240001",symbol="A",buyer="1",seller="2",quantity="10",rate="5",amount="50",date="2026-07-24")
    def test_duplicate(self):
        with self.assertRaises(ValueError): normalize([self.row(),self.row()],"socrate")
    def test_invalid_amount(self):
        with self.assertRaises(ValueError): normalize([dict(self.row(),amount="51")],"socrate")
    def test_date(self):
        with self.assertRaises(ValueError): normalize([dict(self.row(),date="2026-07-23")],"socrate")
    def test_empty(self):
        with self.assertRaises(ValueError): normalize([],"socrate")
    def test_filter_preserves_volume(self):
        second=dict(self.row(),transaction="202607240002",quantity="2",rate="4",amount="8")
        a=aggregates(normalize([self.row(),second],"socrate"))["A"]
        self.assertEqual((a["volume"],a["turnover"],a["low"],a["quantity_ge_10_low"]),(Decimal(12),Decimal(58),Decimal(4),Decimal(5)))
    def test_decimal_delta(self):
        self.assertEqual(delta(Decimal("4"),Decimal("5"))["signed_pct"],"-20.0")
    def test_samir_normalization(self):
        row=self.row()
        row["contract_no"]=row.pop("transaction")
        row["stock_symbol"]=row.pop("symbol")
        row["amount"]="50.00"
        self.assertEqual(normalize([row],"samir"),normalize([self.row()],"socrate"))
