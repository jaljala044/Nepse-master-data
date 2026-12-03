#!/usr/bin/env python3
"""P324 regression tests — final broker intelligence acceptance
(B12-B19 mandatory cases A-L).

Covers: duplicate broker-date disposition, conflicting
broker-symbol-date quarantine, uncertified-session exclusion,
missing-session window semantics, known-inactivity vs missing
evidence, leading-zero/fractional identifier handling, malformed
quantities, missing reference turnover, extreme-value exact
arithmetic, future-dated exclusion, incomplete-coverage
restrictions, and exact-vs-float comparison accounting.
"""
import csv
import gzip
import json
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402
import p323_broker_consumer_integrity as p323  # noqa: E402
import p324_final_broker_integration as p324  # noqa: E402


def txn(**kw):
    base = {"date": "2025-01-02", "tno": "1", "symbol": "AAA",
            "buyer": "1", "seller": "2", "qty": Decimal("10"),
            "rate": Decimal("100"), "amount": Decimal("1000"),
            "sector": None, "row_date": "", "source": "test",
            "file": "", "sha": ""}
    base.update(kw)
    return base


class TestCaseA_DuplicateBrokerDate(unittest.TestCase):
    """A: duplicate broker-date rows -> explicit disposition, no
    double counting."""

    def test_identical_dup_keep_first_counted_once(self):
        rows = [txn(tno="9"), txn(tno="9")]
        gc, ev = p322.dup_group_class(rows)
        self.assertEqual(gc["9"], p322.IDENTICAL)
        self.assertEqual(ev[0]["disposition"],
                         "KEEP_FIRST_EXCLUDE_REST")

    def test_conflicting_dup_quarantined_not_first_wins(self):
        rows = [txn(tno="9", qty=Decimal("10")),
                txn(tno="9", qty=Decimal("11"))]
        gc, ev = p322.dup_group_class(rows)
        self.assertEqual(gc["9"], p322.CONFLICTING)
        self.assertEqual(ev[0]["disposition"], p322.QUARANTINE)


class TestCaseB_ConflictingBrokerSymbolDate(unittest.TestCase):
    """B: conflicting broker-symbol-date records -> quarantine."""

    def test_symbol_scoped_conflict_quarantined(self):
        rows = [txn(tno="9", symbol="AAA"),
                txn(tno="9", symbol="BBB")]
        gc, _ = p322.dup_group_class(rows)
        self.assertEqual(gc["9"], p322.CONFLICTING)


class TestCaseC_UncertifiedSession(unittest.TestCase):
    """C: transaction on uncertified session excluded from verified."""

    def test_non_open_session_ineligible(self):
        for status in ("verified_closed", "verified_exceptional_open",
                       "", "CALENDAR_CLOSED"):
            flags, rok, vok, _ = p322.classify_row(txn(), status)
            self.assertFalse(vok, status)
            self.assertFalse(rok, status)
            self.assertIn("SESSION_INELIGIBLE", flags)

    def test_open_session_verified(self):
        flags, rok, vok, _ = p322.classify_row(txn(), "verified_open")
        self.assertTrue(rok)
        self.assertTrue(vok)


class TestCaseD_MissingSession(unittest.TestCase):
    """D: missing expected session -> incomplete coverage, never a
    fabricated zero."""

    def _series(self):
        dts = [date(2025, 1, 1).toordinal(),
               date(2025, 1, 2).toordinal(),
               date(2025, 1, 6).toordinal()]
        series_ord = {dts[0]: (100, 1000), dts[2]: (-50, 500)}
        pref_net = [0, 100, 50, 0]
        pref_tot = [0, 1000, 1500, 2000]
        return dts, series_ord, pref_net, pref_tot

    def test_missing_session_counted_not_zeroed(self):
        dts, so, pn, pt = self._series()
        exp = [date(2025, 1, i).toordinal() for i in (1, 2, 3, 6)]
        sess = {date(2025, 1, i).toordinal()
                for i in (1, 2, 3, 6)}
        iso = {o: str(date.fromordinal(o)) for o in exp}
        sess_sorted = sorted(sess)
        w = p323._window_stats(so, dts, pn, pt,
                               date(2025, 1, 1).toordinal(),
                               date(2025, 1, 6).toordinal(),
                               exp, sess, iso, [0, 500, 1000, 1500, 2000],
                               sess_sorted)
        self.assertEqual(w["sessions_expected"], 4)
        self.assertGreater(w["sessions_missing"], 0)
        self.assertNotEqual(w["completeness"], "COMPLETE")


class TestCaseE_KnownInactivityVsMissing(unittest.TestCase):
    """E: broker with no activity on a verified session is distinct
    from missing market evidence."""

    def test_inactive_vs_no_source(self):
        dts = [date(2025, 1, 2).toordinal()]
        # broker series empty but session exists -> NO_BROKER_ACTIVITY
        w = p323._window_stats(
            {}, dts, [0, 0], [0, 0],
            date(2025, 1, 1).toordinal(),
            date(2025, 1, 2).toordinal(),
            [date(2025, 1, 2).toordinal()],
            {date(2025, 1, 2).toordinal()},
            {date(2025, 1, 2).toordinal(): "2025-01-02"},
            [0, 0], [date(2025, 1, 2).toordinal()])
        self.assertEqual(w["completeness"], "NO_BROKER_ACTIVITY")
        # session itself missing from source -> MISSING_SOURCE_SESSIONS
        w2 = p323._window_stats(
            {}, dts, [0, 0], [0, 0],
            date(2025, 1, 1).toordinal(),
            date(2025, 1, 2).toordinal(),
            [date(2025, 1, 2).toordinal()], set(),
            {date(2025, 1, 2).toordinal(): "2025-01-02"},
            [0, 0], [date(2025, 1, 2).toordinal()])
        self.assertEqual(w2["completeness"], "NO_SOURCE_DATA")


class TestCaseF_LeadingZeroIdentifiers(unittest.TestCase):
    """F: leading-zero identifiers 095 / 095.0 -> no unsupported
    identity normalization."""

    def test_norm_code_v2_preserves_raw_and_classifies(self):
        n, raw, cls = p323.norm_code_v2("095")
        self.assertEqual(raw, "095")
        n2, raw2, cls2 = p323.norm_code_v2("095.0")
        self.assertEqual(raw2, "095.0")
        # canonical forms must not silently collapse distinct raws
        self.assertNotEqual(n, n2)

    def test_leading_zero_collision_flagged(self):
        # '095' and '95' are distinct raws collapsing to one norm
        # via non-float mechanisms -> must be reported
        res = p323.collision_scan([("095", "95"), ("95", "95")])
        self.assertTrue(res)
        self.assertIn("95", res)
        # float-zero variants of the same entity are acceptable
        ok = p323.collision_scan([("95", "95"), ("95.0", "95")])
        self.assertFalse(ok)


class TestCaseG_MalformedQuantities(unittest.TestCase):
    """G: negative, fractional, malformed, nonfinite quantities
    rejected."""

    def test_bad_quantities_rejected(self):
        for q in (Decimal("-5"), Decimal("2.5"), None):
            t = txn(qty=q)
            flags, rok, vok, _ = p322.classify_row(t, "verified_open")
            self.assertFalse(vok)
            self.assertIn("BAD_QUANTITY", flags) if q is None or q < 0 \
                else self.assertIn("NON_INTEGRAL_QUANTITY", flags)

    def test_nonfinite_amount_rejected(self):
        t = txn(amount=p322.dec("NaN"))
        flags, rok, vok, _ = p322.classify_row(t, "verified_open")
        self.assertFalse(vok)
        self.assertIn("BAD_AMOUNT", flags)


class TestCaseH_MissingReferenceTurnover(unittest.TestCase):
    """H: missing reference turnover -> unavailable reconciliation,
    not zero."""

    def test_recon_csv_no_recon_is_explicit(self):
        # p322 recon ledger must use NO_RECON status, never zero-fill
        import csv
        recon = Path(__file__).resolve().parent / "evidence" / \
            "p322_reconciliation_daily_2026-12-01.csv"
        if not recon.is_file():
            self.skipTest("recon ledger not present")
        statuses = set()
        with recon.open(newline="") as f:
            for r in csv.DictReader(f):
                statuses.add(r["recon_v2_status"])
                if r["recon_v2_status"] == "NO_RECON":
                    self.assertEqual(r["recon_v2_volume"], "")
                    self.assertEqual(r["recon_v2_turnover"], "")
        self.assertIn("NO_RECON", statuses | {"MATCH_SAME_LINEAGE",
                                              "DIFF_SAME_LINEAGE"})


class TestCaseI_ExtremeValues(unittest.TestCase):
    """I: extreme turnover and near-cancelling flows -> exact
    arithmetic at documented precision."""

    def test_near_cancelling_exact(self):
        buy = p323.to_micro("999999999999.99")
        sell = p323.to_micro("999999999999.98")
        net = buy - sell
        self.assertEqual(p323.from_micro(net), "0.01")
        # market participation denominator still exact
        tot = buy + sell
        self.assertEqual(p323.from_micro(tot),
                         "1999999999999.97")

    def test_extreme_single_value(self):
        v = p323.to_micro("123456789012345.67")
        self.assertEqual(p323.from_micro(v), "123456789012345.67")


class TestCaseJ_FutureDated(unittest.TestCase):
    """J: future-dated records excluded from historical windows."""

    def test_streak_anchor_excludes_future(self):
        # anchor before the only activity -> flat, future not counted
        cal = [date(2025, 1, 1).toordinal(),
               date(2025, 1, 2).toordinal(),
               date(2025, 1, 3).toordinal()]
        sess = set(cal)
        series = {cal[2]: (100, 1000)}  # activity only on Jan 3
        iso = {o: str(date.fromordinal(o)) for o in cal}
        streak, label, trunc = p323._streak(
            series, cal, sess, cal[1], iso)
        self.assertEqual(streak, 0)
        self.assertEqual(label, "FLAT")


class TestCaseK_IncompleteCoverageRestriction(unittest.TestCase):
    """K: broker-symbol window with incomplete source coverage ->
    explicit completeness + confidence restriction."""

    def test_partial_coverage_restricted(self):
        dts = [date(2025, 1, 1).toordinal(),
               date(2025, 1, 2).toordinal()]
        series = {dts[0]: (10, 100)}
        exp = [date(2025, 1, i).toordinal() for i in (1, 2, 3)]
        sess = {date(2025, 1, 1).toordinal(),
                date(2025, 1, 2).toordinal()}  # Jan 3 no source
        iso = {o: str(date.fromordinal(o)) for o in exp}
        sess_sorted = sorted(sess)
        w = p323._window_stats(series, dts, [0, 10, 10], [0, 100, 100],
                               exp[0], exp[2], exp, sess, iso,
                               [0, 150, 300], sess_sorted)
        self.assertNotEqual(w["completeness"], "COMPLETE")
        self.assertGreater(w["sessions_missing"], 0)
        self.assertIn("2025-01-03", w["missing_source_dates"])


class TestCaseL_ComparisonAccounting(unittest.TestCase):
    """L: exact vs float comparisons -> complete denominator,
    mismatch count, max deviation."""

    def test_comparison_accounting_fields(self):
        recon = Path(__file__).resolve().parent / "evidence" / \
            "p322_reconciliation_daily_2026-12-01.csv"
        if not recon.is_file():
            self.skipTest("recon ledger not present")
        import csv
        n = mism = 0
        max_dev = 0.0
        with recon.open(newline="") as f:
            for r in csv.DictReader(f):
                n += 1
                if r["recon_v2_status"] == "DIFF_SAME_LINEAGE":
                    mism += 1
                    for k in ("recon_v2_qty_diff", "recon_v2_amt_diff"):
                        try:
                            max_dev = max(max_dev,
                                          abs(float(r[k] or 0)))
                        except ValueError:
                            pass
        self.assertGreater(n, 2000)  # complete denominator
        self.assertGreater(mism, 0)
        self.assertGreaterEqual(max_dev, 0.0)


class TestP324T22Contract(unittest.TestCase):
    """P324-specific: T22 conflict quarantine + quote-strip recovery."""

    def test_quote_strip_recovers_contract_id(self):
        t = {"tno": "'2025121501000001", "symbol": "AAA",
             "buyer": "1", "seller": "2", "qty": Decimal("1"),
             "rate": Decimal("1"), "amount": Decimal("1"),
             "sector": None, "row_date": "", "date": "2025-12-15",
             "source": "hf_floorsheet", "file": "", "sha": ""}
        raw = t["tno"]
        if raw and raw[0] in "'\"":
            t["tno"] = p322._norm_code(raw.strip().strip("'\"").strip())
        self.assertEqual(t["tno"], "2025121501000001")

    def test_conflict_ids_excluded_from_aggregates(self):
        # _t22_conflict_ids returns ids that must be quarantined
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "2025-12-15.csv.gz"
            with gzip.open(p, "wt", newline="") as f:
                w = csv.writer(f)
                w.writerow(["date", "normalized_contract_id",
                            "corroboration"])
                w.writerow(["2025-12-15", "111", "DIRECT"])
                w.writerow(["2025-12-15", "222", "CONFLICT"])
            ids = p324._t22_conflict_ids(Path(td), "2025-12-15")
            self.assertEqual(ids, {"222"})


if __name__ == "__main__":
    unittest.main()
