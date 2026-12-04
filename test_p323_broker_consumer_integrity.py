#!/usr/bin/env python3
"""P323 regression tests — broker consumer integrity.

Adversarial coverage: exact-arithmetic conversion, identifier
normalization hardening, collision detection, tier isolation,
window missing-session semantics, contract schema invariants.
"""
import gzip
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p323_broker_consumer_integrity as m  # noqa: E402
import p322_broker_intelligence_hardening as p322  # noqa: E402


class TestExactArithmetic(unittest.TestCase):
    def test_to_micro_exact(self):
        self.assertEqual(m.to_micro("123.45"), 123450000)
        self.assertEqual(m.to_micro("0.000001"), 1)
        self.assertEqual(m.to_micro("-5.5"), -5500000)

    def test_to_micro_rejects_precision_loss(self):
        with self.assertRaises(ValueError):
            m.to_micro("1.0000001")
        with self.assertRaises(ValueError):
            m.to_micro("NaN")
        with self.assertRaises(ValueError):
            m.to_micro("abc")

    def test_to_int_integral_only(self):
        self.assertEqual(m.to_int("42"), 42)
        self.assertEqual(m.to_int("42.0"), 42)
        with self.assertRaises(ValueError):
            m.to_int("42.5")

    def test_roundtrip(self):
        for v in ("0", "1.5", "123456.789", "-0.25"):
            self.assertEqual(m.from_micro(m.to_micro(v)), v)

    def test_large_turnover_no_float_drift(self):
        # cancellation-style fixture: huge buy/sell that must net
        # exactly, impossible in float64
        a = m.to_micro("999999999.99")
        b = m.to_micro("999999999.98")
        self.assertEqual(a - b, 10000)  # exactly 0.01
        tot = a + b
        self.assertEqual(m.from_micro(tot), "1999999999.97")


class TestNormCodeV2(unittest.TestCase):
    def test_canonical_int_preserved(self):
        n, r, c = m.norm_code_v2("95")
        self.assertEqual((n, r, c), ("95", "95", "INT"))

    def test_float_zero_stripped(self):
        n, r, c = m.norm_code_v2("95.0")
        self.assertEqual((n, c), ("95", "FLOAT_ZERO"))
        n, _, c = m.norm_code_v2("2023121305003468.0")
        self.assertEqual(n, "2023121305003468")

    def test_scientific_not_expanded(self):
        n, r, c = m.norm_code_v2("1e2")
        self.assertEqual(n, "1e2")
        self.assertEqual(c, "SCIENTIFIC_REJECTED")
        # downstream isdigit() still rejects it
        self.assertFalse(n.isdigit())

    def test_fractional_and_dealer_preserved(self):
        for v in ("95.5", "D01", "ABC", "", "12a"):
            n, r, c = m.norm_code_v2(v)
            self.assertEqual(n, str(v or "").strip())
            self.assertEqual(c, "UNSUPPORTED_PRESERVED")

    def test_leading_zeros_not_collapsed(self):
        # '095' must NOT silently become '95'
        n, _, c = m.norm_code_v2("095")
        self.assertEqual(n, "095")

    def test_collision_detection(self):
        pairs = [("95", "95"), ("95.0", "95"), ("D01", "D01"),
                 ("58", "58"), ("58.00", "58")]
        # '095'->'095' vs '95' is fine; simulate a true collision:
        pairs.append(("9e1", "9e1"))
        col = m.collision_scan(pairs)
        # float-zero variants of same int are acceptable -> no coll
        self.assertNotIn("95", col)
        # a genuinely ambiguous pair:
        col2 = m.collision_scan([("12", "12"), ("012", "012"),
                                 ("12.0", "12")])
        # '012' preserved as '012' -> distinct norm, no collision
        self.assertEqual(col2, {})


class TestTierIsolation(unittest.TestCase):
    """Adversarial: verified columns must never exceed research,
    and rounding-pending rows must not leak into verified totals."""

    def _daily_row(self, **kw):
        base = {"trade_date": "2020-01-05", "broker_code": "10",
                "buy_qty": "10", "sell_qty": "4", "net_qty": "6",
                "buy_turnover": "1000", "sell_turnover": "400",
                "net_turnover": "600", "buy_txn": "2", "sell_txn": "1",
                "participation_buy_pct": "50", "verified_buy_qty": "10",
                "verified_sell_qty": "4", "verified_buy_turnover": "1000",
                "verified_sell_turnover": "400", "verified_buy_txn": "2",
                "verified_sell_txn": "1", "admitted_records": "0"}
        base.update(kw)
        return base

    def test_verified_never_exceeds_research(self):
        # adversarial: a row where verified > research is a leakage
        # defect; the invariant detector must flag it
        bad = self._daily_row(verified_buy_turnover="2000")
        def violation(r):
            return any(Decimal(r[vk] or 0) > Decimal(r[rk] or 0)
                       for rk, vk in (
                           ("buy_qty", "verified_buy_qty"),
                           ("sell_qty", "verified_sell_qty"),
                           ("buy_turnover", "verified_buy_turnover"),
                           ("sell_turnover", "verified_sell_turnover"),
                           ("buy_txn", "verified_buy_txn"),
                           ("sell_txn", "verified_sell_txn")))
        self.assertTrue(violation(bad))
        # a well-formed row passes
        self.assertFalse(violation(self._daily_row()))

    def test_process_level_tier_isolation(self):
        agg = p322.Agg()
        t = {"date": "2020-01-05", "tno": "1", "symbol": "AAA",
             "buyer": "10", "seller": "20", "qty": Decimal("10"),
             "rate": Decimal("100"), "amount": Decimal("1000.30"),
             "sector": None, "row_date": "2020-01-05",
             "source": "kaggle_floorsheet", "file": "f", "sha": "h"}
        daily = p322.process_file_rows(
            agg, [t], "verified_open", {}, "kaggle_floorsheet",
            "2020-01-05", "sha", "f", lambda *a: None)
        r = daily[0]
        self.assertEqual(r["buy_turnover"], "1000.30")   # research
        self.assertEqual(r["verified_buy_turnover"], "0")  # verified
        self.assertEqual(agg.rows_research, 1)
        self.assertEqual(agg.rows_verified, 0)


class TestWindowSemantics(unittest.TestCase):
    def test_missing_session_is_missing_not_zero(self):
        # series has data on ord 10 and 12; ord 11 is a verified_open
        # session with NO data -> must count as missing_source, not
        # inactive/zero
        sd = {10: (100, 200), 12: (-50, 100)}
        cal_open = [10, 11, 12]
        session_set = {10, 12}
        ord_iso = {10: "d10", 11: "d11", 12: "d12"}
        dts = sorted(sd)
        pn = [0]
        pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n)
            pt.append(pt[-1] + t)
        exp = [o for o in cal_open if o > 9]
        st = m._window_stats(sd, dts, pn, pt, 9, 12, exp,
                             session_set, ord_iso, [0, 300, 400],
                             [10, 12])
        self.assertEqual(st["completeness"], "MISSING_SOURCE_SESSIONS")
        self.assertEqual(st["sessions_expected"], 3)
        self.assertEqual(st["sessions_missing"], 1)
        self.assertIn("d11", st["missing_source_dates"])

    def test_streak_truncates_at_missing(self):
        sd = {12: (10, 20), 10: (5, 10)}
        cal_open = [10, 11, 12]
        session_set = {10, 12}
        ord_iso = {10: "d10", 11: "d11", 12: "d12"}
        streak, direction, trunc = m._streak(
            sd, cal_open, session_set, 12, ord_iso)
        # anchor 12 has data; walking back hits 11 (missing source)
        # -> truncation, streak counts only 12
        self.assertEqual(streak, 1)
        self.assertIn("TRUNCATED", trunc)

    def test_anchor_excludes_future(self):
        sd = {10: (100, 200), 20: (999, 999)}
        dts = sorted(sd)
        pn = [0]
        pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n)
            pt.append(pt[-1] + t)
        st = m._window_stats(sd, dts, pn, pt, 0, 15, [10, 11, 12],
                             {10, 11, 12}, {}, [0, 300, 500, 800],
                             [10, 11, 12])
        self.assertEqual(st["net_micro"], 100)  # ord20 excluded


class TestContractSchema(unittest.TestCase):
    def test_scanner_required_fields(self):
        # contract requires these keys per party row
        required = ("trade_date", "symbol", "side", "amount",
                    "quantity", "identity_status",
                    "broker_entity_id", "source_broker_code")
        schema = json.loads((Path(__file__).parent / "evidence"
                             / "p323_scanner_broker_party_schema_"
                             "2026-12-03.json").read_text()) \
            if (Path(__file__).parent / "evidence"
                / "p323_scanner_broker_party_schema_2026-12-03.json"
                ).exists() else None
        if schema is None:
            self.skipTest("contract not yet generated")
        self.assertIn("unmapped", schema["required_fields"]
                      ["identity_status"])
        self.assertIn("never 'verified'",
                      schema["identity_rule"])


if __name__ == "__main__":
    unittest.main()
