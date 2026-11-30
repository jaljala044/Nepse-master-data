import unittest

from tools.lifecycle_floorsheet_first_trade_sweep import validate_contracts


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
        result = validate_contracts(rows)
        self.assertFalse(result["validation_pass"])

    def test_duplicate_contract_ids_fail(self):
        rows = [
            ("HEI", "20220810-0001", 10, 100.0, 1000.0, "2022-08-10"),
            ("HEI", "20220810-0001", 5, 100.0, 500.0, "2022-08-10"),
        ]
        result = validate_contracts(rows)
        self.assertFalse(result["validation_pass"])
        self.assertFalse(result["unique_contract_ids"])

    def test_amount_arithmetic_mismatch_fails(self):
        rows = [("HEI", "20220810-0001", 10, 100.0, 900.0, "2022-08-10")]
        result = validate_contracts(rows)
        self.assertFalse(result["validation_pass"])


if __name__ == "__main__":
    unittest.main()
