import tempfile
import unittest
from pathlib import Path

from tools.lifecycle_floorsheet_first_trade_sweep import (
    DATE_MISMATCH_COUNTS,
    _iter_from_bytes,
    normalize_trade_date,
    validate_contracts,
)
from tools.lifecycle_sweep_postprocess import deduplicate_contracts


class LifecycleSweepIntegrityTests(unittest.TestCase):
    def test_valid_contract_requires_session_date_prefix(self):
        rows = [("HEI", "20220810-0001", 10, 100.0, 1000.0, "2022-08-10")]
        result = validate_contracts(rows)
        self.assertTrue(result["validation_pass"])
        self.assertEqual(result["contract_id_date_prefix_rows"], 1)

    def test_wrong_contract_date_prefix_fails(self):
        rows = [("HEI", "20220811-0001", 10, 100.0, 1000.0, "2022-08-10")]
        result = validate_contracts(rows)
        self.assertFalse(result["validation_pass"])
        self.assertEqual(result["contract_id_date_prefix_rows"], 0)

    def test_missing_contract_id_fails(self):
        rows = [("HEI", "", 10, 100.0, 1000.0, "2022-08-10")]
        self.assertFalse(validate_contracts(rows)["validation_pass"])

    def test_duplicate_contract_ids_fail(self):
        rows = [
            ("HEI", "20220810-0001", 10, 100.0, 1000.0, "2022-08-10"),
            ("HEI", "20220810-0001", 5, 100.0, 500.0, "2022-08-10"),
        ]
        result = validate_contracts(rows)
        self.assertFalse(result["validation_pass"])
        self.assertFalse(result["unique_contract_ids"])

    def test_mirror_dedup_requires_identical_contracts(self):
        one = ("HEI", "20220810-0001", 10, 100.0, 1000.0, "2022-08-10")
        same = ("HEI", "20220810-0001", 10, 100.0, 1000.0, "2022-08-10")
        conflicting = ("HEI", "20220810-0001", 11, 100.0, 1100.0, "2022-08-10")
        merged, conflicts = deduplicate_contracts([[one], [same]])
        self.assertEqual(len(merged), 1)
        self.assertEqual(conflicts, 0)
        merged, conflicts = deduplicate_contracts([[one], [conflicting]])
        self.assertEqual(len(merged), 1)
        self.assertEqual(conflicts, 1)
        merged, conflicts = deduplicate_contracts([[one, same]])
        self.assertEqual(len(merged), 1)
        self.assertEqual(conflicts, 1)

    def test_row_date_must_match_file_date(self):
        DATE_MISMATCH_COUNTS["test_date_mismatch"] = 0
        adapter = {
            "kind": "csv", "sym": 0, "contract": 1, "qty": 2,
            "rate": 3, "amount": 4, "skip_header": 1, "date_col": 5,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "2022-08-10.csv"
            raw = b"symbol,contract,qty,rate,amount,date\nHEI,20220811-1,1,10,10,2022-08-11\n"
            rows = list(_iter_from_bytes(raw, path, "test_date_mismatch", adapter, {}))
        self.assertEqual(rows, [])
        self.assertEqual(DATE_MISMATCH_COUNTS["test_date_mismatch"], 1)
        self.assertEqual(normalize_trade_date("2022/08/10"), "2022-08-10")

    def test_amount_arithmetic_mismatch_fails(self):
        rows = [("HEI", "20220810-0001", 10, 100.0, 900.0, "2022-08-10")]
        self.assertFalse(validate_contracts(rows)["validation_pass"])


if __name__ == "__main__":
    unittest.main()
