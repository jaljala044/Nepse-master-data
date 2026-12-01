import json
import unittest
from pathlib import Path

from tools.p270_contract_exception_revalidation import (
    broker_code_ok, dec, norm_contract_id, parse_reason, validate,
)

ROOT = Path(__file__).resolve().parent


class TestP270Evidence(unittest.TestCase):
    def test_validate_committed_evidence(self):
        r = validate()
        self.assertEqual(r["gap_rows"], 378)
        self.assertEqual(r["reproduced"], 378)
        self.assertEqual(r["admitted_records"], 0)

    def test_all_exceptions_reproduced_from_raw_bytes(self):
        d = json.loads((ROOT / "evidence/p270_contract_exception_revalidation_2026-12-01.json").read_text())
        self.assertEqual(d["totals"]["reproduced"], 378)
        self.assertEqual(d["totals"]["not_reproduced"], 0)
        self.assertEqual(d["by_exception_type"]["AMOUNT_ARITHMETIC_MISMATCH"], 204)
        self.assertEqual(d["by_exception_type"]["CONTRACT_ID_DUPLICATE"], 173)
        self.assertEqual(d["by_exception_type"]["BROKER_CODE_SYNTAX_FAIL"], 1)

    def test_amount_diffs_are_sub_unit(self):
        d = json.loads((ROOT / "evidence/p270_contract_exception_revalidation_2026-12-01.json").read_text())
        self.assertEqual(d["amount_diff_buckets"], {"SUB_UNIT": 204})
        for r in d["results"]:
            if r["exception_type"] == "AMOUNT_ARITHMETIC_MISMATCH":
                self.assertLessEqual(float(r["diff_abs"]), 0.5)

    def test_duplicates_are_identical_row_pairs(self):
        d = json.loads((ROOT / "evidence/p270_contract_exception_revalidation_2026-12-01.json").read_text())
        dups = [r for r in d["results"] if r["exception_type"] == "CONTRACT_ID_DUPLICATE"]
        self.assertEqual(len(dups), 173)
        for r in dups:
            self.assertEqual(r["occurrences"], 2)
            self.assertTrue(r["identical_rows"])

    def test_zero_admission(self):
        d = json.loads((ROOT / "evidence/p270_contract_exception_revalidation_2026-12-01.json").read_text())
        self.assertEqual(d["admitted_records"], 0)
        self.assertFalse(d["production_activation"])


class TestP270Helpers(unittest.TestCase):
    def test_parse_reason_variants(self):
        a = parse_reason("AMOUNT_ARITHMETIC_MISMATCH in data/x.csv row 1305")
        self.assertEqual((a["exception_type"], a["source_file"], a["row_number"]),
                         ("AMOUNT_ARITHMETIC_MISMATCH", "data/x.csv", 1305))
        b = parse_reason("CONTRACT_ID_DUPLICATE in data/y.csv row ")
        self.assertEqual((b["exception_type"], b["row_number"]), ("CONTRACT_ID_DUPLICATE", 0))
        c = parse_reason("BROKER_CODE_SYNTAX_FAIL in data/z.csv row 1206")
        self.assertEqual(c["row_number"], 1206)

    def test_dec_and_norm(self):
        self.assertEqual(dec("1,234.50"), dec("1234.5"))
        self.assertIsNone(dec(""))
        self.assertEqual(norm_contract_id("201501292457886.0"), "201501292457886")

    def test_broker_code_ok(self):
        self.assertTrue(broker_code_ok("36"))
        self.assertTrue(broker_code_ok("36.0"))
        self.assertFalse(broker_code_ok(""))
        self.assertFalse(broker_code_ok("1000"))


if __name__ == "__main__":
    unittest.main()
