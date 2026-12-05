#!/usr/bin/env python3
"""T06 regression tests — adjustment-factor safety gate."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
import agent10_adjustment_safety as sf


def base(**kw):
    c = {
        "security_id": "GBBL", "action_type": "bonus",
        "ex_date": "2026-09-15", "factor": 1.10,
        "declared_percent": 10.0, "unit_verified": True,
        "approval_status": "VERIFIED_APPROVED",
        "application_id": 123, "symbol": "GBBL",
        "fiscal_year": "2082-2083",
        "published_or_added_date": "2026-08-01",
    }
    c.update(kw)
    return c


CTX = {"applied_keys": set(), "data_timestamp": "2026-09-20"}


class AcceptTest(unittest.TestCase):
    def test_clean_candidate_accepted(self):
        self.assertEqual(sf.validate_adjustment(base(), CTX), [])


class RejectTests(unittest.TestCase):
    def test_unit_unverified(self):
        self.assertIn("UNIT_UNVERIFIED",
                      sf.validate_adjustment(
                          base(unit_verified=False), CTX))

    def test_missing_ex_date(self):
        self.assertIn("MISSING_EFFECTIVE_DATE",
                      sf.validate_adjustment(
                          base(ex_date=None,
                               effective_date=None), CTX))

    def test_duplicate_adjustment(self):
        ctx = dict(CTX)
        ctx["applied_keys"] = {"GBBL|2026-09-15"}
        self.assertIn("DUPLICATE_ADJUSTMENT",
                      sf.validate_adjustment(base(), ctx))

    def test_superseded_notice(self):
        ctx = dict(CTX)
        ctx["superseded_amounts"] = {999: {"cashDividend": 5.0}}
        ctx["candidate_amounts"] = {"cashDividend": 10.0}
        self.assertIn("SUPERSEDED_OR_CONFLICTING_NOTICE",
                      sf.validate_adjustment(base(), ctx))

    def test_unverified_approval(self):
        self.assertIn("UNVERIFIED_APPROVAL",
                      sf.validate_adjustment(
                          base(approval_status="DECLARED_UNATTESTED"),
                          CTX))

    def test_lookahead(self):
        self.assertIn("LOOKAHEAD_BIAS",
                      sf.validate_adjustment(
                          base(published_or_added_date="2026-10-01"),
                          CTX))

    def test_factor_unit_mismatch_x100(self):
        # bonusShare stored x100-ambiguous: declared 6.5% but factor
        # computed as 7.5 (650%) -> reject
        self.assertIn("FACTOR_UNIT_MISMATCH",
                      sf.validate_adjustment(
                          base(factor=7.5, declared_percent=6.5),
                          CTX))

    def test_factor_unit_match(self):
        self.assertEqual(sf.validate_adjustment(
            base(factor=1.065, declared_percent=6.5), CTX), [])

    def test_reversed_merger_direction(self):
        ctx = dict(CTX)
        ctx["verified_merger_direction"] = "NIBL:MEGA"
        self.assertIn("REVERSED_OR_UNVERIFIED_RATIO_DIRECTION",
                      sf.validate_adjustment(
                          base(action_type="merger",
                               swap_ratio_direction="MEGA:NIBL"),
                          ctx))

    def test_multiple_violations_all_reported(self):
        v = sf.validate_adjustment(
            base(unit_verified=False, ex_date=None,
                 approval_status="DECLARED_UNATTESTED"), CTX)
        self.assertIn("UNIT_UNVERIFIED", v)
        self.assertIn("MISSING_EFFECTIVE_DATE", v)
        self.assertIn("UNVERIFIED_APPROVAL", v)


if __name__ == "__main__":
    unittest.main()
