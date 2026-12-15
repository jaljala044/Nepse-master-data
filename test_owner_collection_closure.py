import hashlib
import unittest

from tools.build_agent2_exception_registers import (
    OWNER_CLOSURE_BLOB_SHA1, OWNER_CLOSURE_COMMIT, OWNER_CLOSURE_NAME,
    OUT, validate_owner_closure,
)


class OwnerClosureIntegrationTests(unittest.TestCase):
    def test_committed_owner_register_is_exact_pinned_source(self):
        raw = (OUT / OWNER_CLOSURE_NAME).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + bytes([0]) + raw).hexdigest()
        self.assertEqual(blob, OWNER_CLOSURE_BLOB_SHA1)
        self.assertEqual(validate_owner_closure(raw)["date"], "2026-12-13")
        self.assertEqual(OWNER_CLOSURE_COMMIT, "9cdbb545297eeb0ae05d279babad72b164b0a84b")

    def test_mpfl_owner_chart_and_turnover_remain_uncertified(self):
        payload = validate_owner_closure((OUT / OWNER_CLOSURE_NAME).read_bytes())
        mpfl = next(r for r in payload["records"] if r["symbol"] == "MPFL")
        chart = mpfl["owner_approved_chart_ohlc"]
        self.assertEqual((chart["provider"], chart["open"], chart["high"],
                          chart["low"], chart["close"]),
                         ("ShareHub", "92.64", "93.19", "92.64", "93.19"))
        self.assertEqual(mpfl["owner_accepted_turnover_npr"], "6050")
        self.assertFalse(chart["adjustment_factor_verified"])
        self.assertFalse(mpfl["independently_certified"])
        self.assertFalse(mpfl["admitted"])

    def test_cycl_observed_turnover_is_not_regular_board_certification(self):
        payload = validate_owner_closure((OUT / OWNER_CLOSURE_NAME).read_bytes())
        cycl = next(r for r in payload["records"] if r["symbol"] == "CYCL")
        self.assertEqual(cycl["owner_approved_chart_ohlcv"]["provider"], "NepseAlpha")
        self.assertEqual(cycl["owner_accepted_observed_turnover_npr"], "5436.10")
        self.assertIsNone(cycl["owner_accepted_turnover_npr"])
        self.assertEqual(cycl["observed_turnover_scope"],
                         "ALL_RECOVERED_TRANSACTIONS_SEGMENT_UNVERIFIED")
        self.assertEqual(cycl["technical_status"], "NO_TRADE_CONFLICT_PRESERVED")
        self.assertFalse(cycl["independently_certified"])
        self.assertFalse(cycl["admitted"])

    def test_rejects_modified_or_truncated_owner_register(self):
        raw = (OUT / OWNER_CLOSURE_NAME).read_bytes()
        for altered in (raw + b" ", raw[:-1], b"{}"):
            with self.subTest(length=len(altered)):
                with self.assertRaises(AssertionError):
                    validate_owner_closure(altered)

    def test_owner_approval_never_changes_admission_controls(self):
        payload = validate_owner_closure((OUT / OWNER_CLOSURE_NAME).read_bytes())
        self.assertIs(payload["recollect"], False)
        self.assertEqual(payload["owner_review"], "CLOSED")
        self.assertEqual(payload["collection"], "CLOSED")
        self.assertTrue(all(r["admitted"] is False for r in payload["records"]))
        self.assertTrue(all(r["independently_certified"] is False for r in payload["records"]))


if __name__ == "__main__":
    unittest.main()
