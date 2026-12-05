#!/usr/bin/env python3
"""Regression tests for agent10_ca_clearance unit verification and
tier semantics. CI-safe: operates on synthetic inputs, never requires
the local capture corpus."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
import agent10_ca_clearance as cl


class UnitStatusTest(unittest.TestCase):
    PCTS = [{"value": 10.0}, {"value": 2.1}, {"value": 0.065}]

    def test_cash_dividend_direct_percent(self):
        u = cl.unit_status({}, {"dividends_notice.cashDividend": 10.0},
                            self.PCTS)
        self.assertEqual(u["cashDividend"]["unit"], "percent")

    def test_cash_dividend_no_match_unverified(self):
        u = cl.unit_status({}, {"dividends_notice.cashDividend": 7.5},
                            self.PCTS)
        self.assertEqual(u["cashDividend"]["unit"], "unverified")

    def test_bonus_share_x100_hypothesis(self):
        # bonusShare 0.065 -> x100 = 6.5%? use pcts containing it
        pcts = [{"value": 6.5}]
        u = cl.unit_status({}, {"dividends_notice.bonusShare": 0.065},
                            pcts)
        self.assertEqual(u["bonusShare"]["unit"], "x100_shares_per_share")

    def test_bonus_share_direct_percent(self):
        u = cl.unit_status({}, {"dividends_notice.bonusShare": 10.0},
                            self.PCTS)
        self.assertEqual(u["bonusShare"]["unit"], "percent")

    def test_agent4_flags_take_precedence(self):
        # Agent 4 flag says direct match even though own pcts miss
        u = cl.unit_status(
            {"div_direct_pct_match": True,
             "bonus_direct_pct_match": True},
            {"dividends_notice.cashDividend": 9.9,
             "dividends_notice.bonusShare": 8.8}, [])
        self.assertEqual(u["cashDividend"]["unit"], "percent")
        self.assertEqual(u["bonusShare"]["unit"], "percent")

    def test_agent4_x100_flag(self):
        u = cl.unit_status(
            {"bonus_direct_pct_match": False,
             "bonus_x100_pct_match": True},
            {"dividends_notice.bonusShare": 0.05}, [])
        self.assertEqual(u["bonusShare"]["unit"],
                         "x100_shares_per_share")

    def test_right_share_percent(self):
        u = cl.unit_status({}, {"dividends_notice.rightShare": 2.1},
                            self.PCTS)
        self.assertEqual(u["rightShare"]["unit"], "percent")

    def test_empty_amounts_no_fields(self):
        u = cl.unit_status({}, {}, self.PCTS)
        self.assertEqual(u, {})


class InPctsTest(unittest.TestCase):
    def test_tolerance(self):
        pcts = [{"value": 10.0}]
        self.assertTrue(cl._in_pcts(10.005, pcts))
        self.assertFalse(cl._in_pcts(10.1, pcts))
        self.assertFalse(cl._in_pcts("abc", pcts))


class TierSemanticsDocTest(unittest.TestCase):
    """Document the fail-closed tier ordering used in the report."""

    def test_semantics_present_in_source(self):
        src = Path(cl.__file__).read_text()
        for tier in ("VERIFIED_DISTRIBUTION_EVENT",
                     "PARTIALLY_CORROBORATED_EVENT",
                     "PENDING_OCR_EVENT",
                     "ZERO_DISTRIBUTION_EVENT",
                     "NO_PAYLOAD_EVENT",
                     "DECLARED_ONLY"):
            self.assertIn(tier, src)
        self.assertIn("admitted_records", src)


if __name__ == "__main__":
    unittest.main()
