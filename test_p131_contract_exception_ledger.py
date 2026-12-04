import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools/p131_contract_exception_ledger.py"
spec = importlib.util.spec_from_file_location("p131_ledger", TOOL)
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


class TestContractIdNormalization(unittest.TestCase):
    def test_plain_id(self):
        self.assertEqual(ledger.normalize_contract_id("201406182055830"), "201406182055830")

    def test_float_suffix_stripped(self):
        self.assertEqual(ledger.normalize_contract_id("201406182055830.0"), "201406182055830")
        self.assertEqual(ledger.normalize_contract_id("201406182055830.000"), "201406182055830")

    def test_dotted_prefix_keeps_leading_part(self):
        # mirrors sweep: split on "." then strip trailing .0 — same result
        self.assertEqual(ledger.normalize_contract_id("20140618.123"), "20140618")

    def test_whitespace_stripped(self):
        self.assertEqual(ledger.normalize_contract_id("  201406182055830 "), "201406182055830")


class TestPrefixDate(unittest.TestCase):
    def test_valid_prefix(self):
        self.assertEqual(ledger.prefix_date("201609043847654"), "2016-09-04")

    def test_non_year_prefix_rejected(self):
        self.assertEqual(ledger.prefix_date("199901010000001"), "")

    def test_short_id_rejected(self):
        self.assertEqual(ledger.prefix_date("123"), "")

    def test_empty_rejected(self):
        self.assertEqual(ledger.prefix_date(""), "")


class TestRowClassificationSemantics(unittest.TestCase):
    """Mirror the sweep's per-row checks using the same Decimal helpers."""

    def _checks(self, qty_s, rate_s, amount_s, cid="202001020000001", fdate="2020-01-02",
                buyer="1", seller="2", row_date="2020-01-02"):
        p131 = ledger.p131
        qty, rate, amount = p131.dec(qty_s), p131.dec(rate_s), p131.dec(amount_s)
        malformed = qty is None or rate is None or amount is None
        qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
        rate_ok = rate is not None and rate.is_finite() and rate > 0
        amt_ok = (not malformed and amount.is_finite()
                  and abs(amount - qty * rate) <= p131.AMOUNT_TOLERANCE)
        ex = []
        if malformed:
            ex.append("MALFORMED_NUMERIC")
        if not malformed and not amt_ok:
            ex.append("AMOUNT_ARITHMETIC_MISMATCH")
        if not (qty_int and rate_ok):
            ex.append("NONPOSITIVE_OR_INVALID")
        pdate = ledger.prefix_date(ledger.normalize_contract_id(cid))
        if not pdate:
            ex.append("CONTRACT_ID_UNPARSEABLE")
        elif pdate != fdate:
            ex.append("CONTRACT_ID_DATE_PREFIX_MISMATCH")
        return ex

    def test_clean_row_no_exceptions(self):
        self.assertEqual(self._checks("10", "100.0", "1000.0"), [])

    def test_amount_off_by_more_than_tolerance(self):
        ex = self._checks("10", "100.0", "1000.30")
        self.assertIn("AMOUNT_ARITHMETIC_MISMATCH", ex)

    def test_amount_within_tolerance_passes(self):
        self.assertEqual(self._checks("10", "100.0", "1000.005"), [])

    def test_prefix_mismatch_flagged(self):
        ex = self._checks("10", "100.0", "1000.0", cid="202001030000001")
        self.assertIn("CONTRACT_ID_DATE_PREFIX_MISMATCH", ex)

    def test_nonpositive_qty_flagged(self):
        ex = self._checks("0", "100.0", "0.0")
        self.assertIn("NONPOSITIVE_OR_INVALID", ex)

    def test_malformed_amount_flagged(self):
        ex = self._checks("10", "100.0", "abc")
        self.assertIn("MALFORMED_NUMERIC", ex)
        self.assertNotIn("AMOUNT_ARITHMETIC_MISMATCH", ex)


if __name__ == "__main__":
    unittest.main()
