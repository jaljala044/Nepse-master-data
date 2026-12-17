"""Regression tests for Agent-8 turnover source parsing integrity."""
import csv
import gzip
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from tools import a8_turnover_advancement as advancement
from tools import a8_turnover_final_packaging as packaging
from tools import a8_turnover_successor_qualification as qualification


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


class Agent8AmountParsingTests(unittest.TestCase):
    def test_missing_and_nonfinite_values_are_not_zero(self):
        for module in (advancement, qualification):
            self.assertIsNone(module.dec(None))
            self.assertIsNone(module.dec(""))
            self.assertIsNone(module.dec("NaN"))
            self.assertIsNone(module.dec("Infinity"))
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                module.required_dec(None, "fixture")
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                module.required_dec("NaN", "fixture")

    def test_absent_transaction_sample_is_not_reported_as_zero(self):
        self.assertEqual(
            advancement.transaction_sum_display({}), "NO_MATCHING_ROWS")
        self.assertEqual(
            advancement.transaction_sum_display({"tx-1": advancement.required_dec("100", "test")}),
            "100")

    def test_rounding_package_requires_all_three_source_sums(self):
        max_delta, disposition, note = packaging.rounding_result(
            {"kaggle": "100", "chukul": "100.2", "hf": "UNAVAILABLE"},
            "100.1",
        )
        self.assertIsNone(max_delta)
        self.assertEqual(disposition, "ROUNDING_UNRESOLVED")
        self.assertIn("hf", note)

    def test_rounding_package_explains_only_complete_finite_sources(self):
        max_delta, disposition, note = packaging.rounding_result(
            {"kaggle": "100", "chukul": "100.2", "hf": "100.1"},
            "100.1",
        )
        self.assertEqual(max_delta, Decimal("0.1"))
        self.assertEqual(disposition, "ROUNDING_EXPLAINED")
        self.assertIn("All three", note)

    def test_rounding_package_rejects_large_delta_and_invalid_ledger(self):
        _max_delta, disposition, _note = packaging.rounding_result(
            {"kaggle": "100", "chukul": "100", "hf": "100"},
            "102",
        )
        self.assertEqual(disposition, "ROUNDING_UNRESOLVED")
        with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
            packaging.rounding_result(
                {"kaggle": "100", "chukul": "100", "hf": "100"},
                "NaN",
            )

    def test_aphl_resolution_pass_requires_exact_official_match_and_exclusion(self):
        verdict, note = packaging.aphl_resolution("14950505.70", "14950505.7", False)
        self.assertEqual(verdict, "PASS_LEDGER_CORROBORATED")
        self.assertIn("exactly matches", note)
        verdict, _note = packaging.aphl_resolution("14950505.70", "14950505.7", True)
        self.assertEqual(verdict, "HOLD_OFFICIAL_MISMATCH")

    def test_aphl_resolution_holds_missing_or_mismatched_official_sum(self):
        verdict, _note = packaging.aphl_resolution(None, "14950505.7", False)
        self.assertEqual(verdict, "HOLD_OFFICIAL_SUM_UNAVAILABLE")
        verdict, _note = packaging.aphl_resolution("14950505.71", "14950505.7", False)
        self.assertEqual(verdict, "HOLD_OFFICIAL_MISMATCH")

    def test_advancement_csv_sum_rejects_invalid_amount_instead_of_partial_sum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.csv"
            write_csv(path, ["date", "stock_symbol", "amount"], [
                {"date": "2024-01-02", "stock_symbol": "AAA", "amount": "100"},
                {"date": "2024-01-02", "stock_symbol": "AAA", "amount": "NaN"},
            ])
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                advancement.load_symbol_date_sum(path)

    def test_advancement_rejects_amount_without_symbol_or_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.csv"
            write_csv(path, ["date", "stock_symbol", "amount"], [
                {"date": "2024-01-02", "stock_symbol": "AAA", "amount": "100"},
                {"date": "2024-01-02", "stock_symbol": "", "amount": "25"},
            ])
            with self.assertRaisesRegex(ValueError, "unkeyed_transaction_row"):
                advancement.load_symbol_date_sum(path)

    def test_advancement_official_json_corruption_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            official = staging / "l4_official_today_price"
            official.mkdir()
            (official / "2024-01-02.json").write_text("[", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid_official_daily_json"):
                advancement.build_extra_indexes(staging)

    def test_successor_kaggle_sum_rejects_missing_amount(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            path = staging / "nepse_historical_floorsheet" / "2024"
            path.mkdir(parents=True)
            source = path / "2024_01_02_floorsheet.csv"
            write_csv(source, ["Symbol", "Amount"], [
                {"Symbol": "AAA", "Amount": "100"},
                {"Symbol": "AAA", "Amount": ""},
            ])
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                qualification.floorsheet_sum_for(
                    staging, "kaggle", "AAA", "2024-01-02")

    def test_successor_kaggle_rejects_amount_without_symbol(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            path = staging / "nepse_historical_floorsheet" / "2024"
            path.mkdir(parents=True)
            source = path / "2024_01_02_floorsheet.csv"
            write_csv(source, ["Symbol", "Amount"], [
                {"Symbol": "AAA", "Amount": "100"},
                {"Symbol": "", "Amount": "25"},
            ])
            with self.assertRaisesRegex(ValueError, "unkeyed_kaggle_transaction"):
                qualification.floorsheet_sum_for(
                    staging, "kaggle", "AAA", "2024-01-02")

    def test_successor_hf_sum_rejects_missing_amount(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            path = staging / "hf_floorsheet"
            path.mkdir(parents=True)
            source = path / "2024-01-02.csv.gz"
            with gzip.open(source, "wt", encoding="utf-8", newline="") as stream:
                stream.write("stock_symbol,amount\nAAA,100\nAAA,\n")
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                qualification.floorsheet_sum_for(
                    staging, "hf", "AAA", "2024-01-02")

    def test_successor_chukul_sum_rejects_nonfinite_amount(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            path = staging / "chukul_floorsheet" / "bydate"
            path.mkdir(parents=True)
            (path / "2024-01-02.json").write_text(
                '[{"symbol":"AAA","amount":100},'
                '{"symbol":"AAA","amount":NaN}]',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "invalid_or_missing_amount"):
                qualification.floorsheet_sum_for(
                    staging, "chukul", "AAA", "2024-01-02")


if __name__ == "__main__":
    unittest.main()
