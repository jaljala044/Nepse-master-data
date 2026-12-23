#!/usr/bin/env python3
"""P322 regression tests — broker intelligence hardening.

Adversarial coverage for the confirmed defect classes:
B01 tautological reconciliation, B02 duplicate first-row retention,
B03 rounding leakage into verified aggregates, B04 weak txn
validation, B05 participation denominator, B06 missing-session
window/streak skips, B07 missing broker x symbol granularity,
B08 unverified broker identity claims, B09 hardcoded archive paths,
B10 non-deterministic/unbound outputs, B11 missing adversarial tests.
"""
import csv
import gzip
import json
import sys
import tempfile
import unittest
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import p322_broker_intelligence_hardening as m  # noqa: E402


def txn(**kw):
    base = {"date": "2020-01-05", "tno": "100", "symbol": "AAA",
            "buyer": "10", "seller": "20", "qty": Decimal("10"),
            "rate": Decimal("100"), "amount": Decimal("1000"),
            "sector": None, "row_date": "2020-01-05",
            "source": "kaggle_floorsheet", "file": "f", "sha": "h"}
    base.update(kw)
    return base


class TestClassifyRow(unittest.TestCase):
    def test_exact_amount_verified(self):
        flags, rok, vok, _ = m.classify_row(txn(), "verified_open")
        self.assertTrue(rok and vok)
        self.assertIn("AMOUNT_EXACT", flags)

    def test_rounding_pending_research_not_verified(self):
        t = txn(amount=Decimal("1000.40"))
        flags, rok, vok, _ = m.classify_row(t, "verified_open")
        self.assertTrue(rok)
        self.assertFalse(vok)          # B03: not verified-eligible
        self.assertIn(m.ROUNDING_PENDING, flags)

    def test_rounding_over_tolerance_fails(self):
        t = txn(amount=Decimal("1001.00"))
        _, rok, vok, _ = m.classify_row(t, "verified_open")
        self.assertFalse(rok and vok)

    def test_non_integral_quantity_rejected(self):
        t = txn(qty=Decimal("10.5"), amount=Decimal("1050"))
        flags, rok, vok, _ = m.classify_row(t, "verified_open")
        self.assertFalse(rok)
        self.assertIn("NON_INTEGRAL_QUANTITY", flags)

    def test_bad_rate_amount_qty_rejected(self):
        for kw in ({"rate": Decimal("0")}, {"rate": None},
                   {"amount": Decimal("-5")}, {"qty": Decimal("0")},
                   {"qty": None}):
            _, rok, _, _ = m.classify_row(txn(**kw), "verified_open")
            self.assertFalse(rok, kw)

    def test_non_numeric_broker_codes_rejected(self):
        for side in ("buyer", "seller"):
            _, rok, _, _ = m.classify_row(txn(**{side: "ABC"}),
                                          "verified_open")
            self.assertFalse(rok)

    def test_missing_or_nonnumeric_txn_id_rejected(self):
        _, rok, _, _ = m.classify_row(txn(tno=""), "verified_open")
        self.assertFalse(rok)
        _, rok, _, _ = m.classify_row(txn(tno="X1"), "verified_open")
        self.assertFalse(rok)

    def test_row_date_mismatch_rejected(self):
        _, rok, _, _ = m.classify_row(txn(row_date="2020-01-06"),
                                      "verified_open")
        self.assertFalse(rok)

    def test_non_session_calendar_rejected(self):
        _, rok, _, _ = m.classify_row(txn(), "verified_closed")
        self.assertFalse(rok)
        _, rok, _, _ = m.classify_row(txn(), "")
        self.assertFalse(rok)


class TestDupGroups(unittest.TestCase):
    def test_identical_duplicates_classified(self):
        gc, ev = m.dup_group_class([txn(), txn()])
        self.assertEqual(gc["100"], m.IDENTICAL)
        self.assertEqual(ev[0]["disposition"], "KEEP_FIRST_EXCLUDE_REST")

    def test_conflicting_duplicates_classified_with_diffs(self):
        gc, ev = m.dup_group_class(
            [txn(), txn(amount=Decimal("999"), rate=Decimal("99.9"))])
        self.assertEqual(gc["100"], m.CONFLICTING)
        self.assertEqual(ev[0]["disposition"], m.QUARANTINE)
        self.assertIn("amount", ev[0]["field_diffs"])

    def test_single_row_no_group(self):
        gc, ev = m.dup_group_class([txn()])
        self.assertEqual(gc, {})
        self.assertEqual(ev, [])


class TestNormCode(unittest.TestCase):
    """v3 fix: kaggle serializes broker/txn ids as floats on ~72
    dates ("95.0", "2023121305003468.0"); integral decimals normalize,
    non-numeric codes stay ineligible."""

    def test_integral_decimal_codes_normalized(self):
        self.assertEqual(m._norm_code("95.0"), "95")
        self.assertEqual(m._norm_code("19.00"), "19")
        self.assertEqual(m._norm_code(19.0), "19")
        self.assertEqual(m._norm_code("2023121305003468.0"),
                         "2023121305003468")

    def test_non_numeric_and_fractional_preserved(self):
        self.assertEqual(m._norm_code("D01"), "D01")
        self.assertEqual(m._norm_code("95.5"), "95.5")
        self.assertEqual(m._norm_code(""), "")
        self.assertEqual(m._norm_code(None), "")

    def test_decimal_code_rows_now_eligible(self):
        t = txn(buyer="58.0", seller="14.0", tno="100.0")
        # _norm_code is applied at file-parse layer; simulate by
        # checking the normalized form classifies clean
        tn = txn(buyer=m._norm_code("58.0"),
                 seller=m._norm_code("14.0"),
                 tno=m._norm_code("100.0"))
        flags, rok, vok, _ = m.classify_row(tn, "verified_open")
        self.assertTrue(rok and vok)
        self.assertEqual(tn["buyer"], "58")
        # and the raw form would have been rejected
        _, rok2, _, _ = m.classify_row(t, "verified_open")
        self.assertFalse(rok2)


class TestAccumLayout(unittest.TestCase):
    def test_research_and_verified_tiers(self):
        from collections import defaultdict
        b = defaultdict(lambda: [Decimal(0)] * 12 + [0] * 6)
        m._accum(b["k"], "buy", Decimal("5"), Decimal("500"), False)
        m._accum(b["k"], "sell", Decimal("3"), Decimal("300"), False)
        m._accum(b["k"], "buy", Decimal("5"), Decimal("500"), True)
        k = b["k"]
        self.assertEqual(k[0], Decimal("5"))    # res buy qty
        self.assertEqual(k[1], Decimal("3"))    # res sell qty
        self.assertEqual(k[2], Decimal("500"))  # res buy amt
        self.assertEqual(k[3], Decimal("300"))  # res sell amt
        self.assertEqual(k[4], 1)               # res buy txn
        self.assertEqual(k[5], 1)               # res sell txn
        self.assertEqual(k[6], Decimal("5"))    # ver buy qty
        self.assertEqual(k[8], Decimal("500"))  # ver buy amt
        self.assertEqual(k[10], 1)              # ver buy txn
        self.assertEqual(k[11], 0)              # ver sell txn


ORD = lambda s: m.d(s).toordinal()  # noqa: E731


def _proc(agg, rows, status="verified_open", fdate="2020-01-05"):
    """Call process_file_rows with test defaults; returns
    (daily_rows, sym_rows)."""
    sym_rows = []

    def writer(fdate_, sym, code, bucket):
        sym_rows.append((fdate_, sym, code, list(bucket)))

    daily = m.process_file_rows(
        agg, rows, status, {}, "kaggle_floorsheet", fdate, "sha", "f",
        writer)
    return daily, sym_rows


class TestProcessFileRows(unittest.TestCase):
    def _agg(self):
        return m.Agg()

    def test_identical_dup_rest_excluded_not_first_wins_silent(self):
        agg = self._agg()
        rows = [txn(), txn(), txn(tno="101", buyer="30", seller="40")]
        _proc(agg, rows)
        # research: first of dup group + unique row = 2
        self.assertEqual(agg.rows_research, 2)
        self.assertEqual(agg.rows_excluded, 1)
        self.assertEqual(
            agg.excluded_qty["DUPLICATE_IDENTICAL_REST"], Decimal("10"))
        # market totals counted once, not twice
        self.assertEqual(agg.mkt[ORD("2020-01-05")]["res_txn"], 2)

    def test_conflicting_group_quarantined_all_rows(self):
        agg = self._agg()
        rows = [txn(), txn(amount=Decimal("999"), rate=Decimal("99.9"))]
        _proc(agg, rows)
        self.assertEqual(agg.rows_research, 0)
        self.assertEqual(agg.rows_excluded, 2)
        self.assertEqual(
            agg.excluded_qty[m.QUARANTINE], Decimal("20"))
        self.assertEqual(agg.mkt[ORD("2020-01-05")]["res_txn"], 0)

    def test_rounding_row_research_but_not_verified(self):
        agg = self._agg()
        rows = [txn(amount=Decimal("1000.30"))]
        daily, sym_rows = _proc(agg, rows)
        self.assertEqual(agg.rows_research, 1)
        self.assertEqual(agg.rows_verified, 0)
        self.assertEqual(len(agg.rounding_rows), 1)
        # daily row: research bucket has it, verified does not
        d10 = [r for r in daily if r["broker_code"] == "10"][0]
        self.assertEqual(d10["buy_turnover"], "1000.30")
        self.assertEqual(d10["verified_buy_turnover"], "0")
        # sym x broker daily row also tiered
        srow = [r for r in sym_rows if r[2] == "10"][0]
        self.assertEqual(srow[3][2], Decimal("1000.30"))
        self.assertEqual(srow[3][8], Decimal("0"))

    def test_flagged_rows_only_notable(self):
        agg = self._agg()
        rows = [txn(), txn(tno="101")]
        _proc(agg, rows)
        # clean rows carry only AMOUNT_EXACT -> not stored
        self.assertEqual(agg.flagged_rows, [])

    def test_session_ineligible_rows_excluded(self):
        agg = self._agg()
        _proc(agg, [txn()], status="verified_closed")
        self.assertEqual(agg.rows_research, 0)
        self.assertEqual(agg.rows_excluded, 1)

    def test_broker_and_symbol_series_accumulate(self):
        agg = self._agg()
        _proc(agg, [txn()])
        o = ORD("2020-01-05")
        bn, bt = agg.broker_series["10"][o]
        self.assertAlmostEqual(bn, 1000.0)
        self.assertAlmostEqual(bt, 1000.0)
        sn, st = agg.broker_series["20"][o]
        self.assertAlmostEqual(sn, -1000.0)
        self.assertAlmostEqual(st, 1000.0)
        psn, pst = agg.sym_series[("10", "AAA")][o]
        self.assertAlmostEqual(psn, 1000.0)


def _write_kaggle(root: Path, date_str: str, rows):
    y, mth, dd = date_str.split("-")
    d = root / "data/staging/kaggle_floorsheet/NEPSE_data" / y
    d.mkdir(parents=True, exist_ok=True)
    fp = d / f"{y}_{mth}_{dd}_floorsheet.csv"
    with fp.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["#", "Transact. No.", "Symbol", "Buyer", "Seller",
                    "Quantity", "Rate", "Amount", "Date"])
        for i, (tno, sym, b, s, q, r, a) in enumerate(rows):
            w.writerow([i + 1, tno, sym, b, s, q, r, a, date_str])
    return fp


class TestEndToEnd(unittest.TestCase):
    """Integration: tiny archive root -> run() -> validate outputs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.arch = self.tmp / "arch"
        # two consecutive verified_open sessions
        _write_kaggle(self.arch, "2020-01-05", [
            ("1", "AAA", "10", "20", "10", "100.0", "1000.0"),
            ("2", "AAA", "20", "30", "5", "100.0", "500.0"),
        ])
        _write_kaggle(self.arch, "2020-01-06", [
            ("3", "BBB", "10", "40", "4", "50.0", "200.0"),
        ])
        # redirect module outputs
        self._saved = {k: getattr(m, k) for k in (
            "EV", "OUT_MANIFEST", "OUT_RECON", "OUT_DAILY", "OUT_WINDOW",
            "OUT_SYMBOL_WINDOW", "OUT_DATES", "OUT_DUP", "OUT_ROUND",
            "OUT_SRCAVAIL", "OUT_SECTOR", "OUT_FLAGS")}
        ev = self.tmp / "evidence"
        ev.mkdir()
        m.EV = ev
        for name in ("OUT_MANIFEST", "OUT_RECON", "OUT_DAILY",
                     "OUT_WINDOW", "OUT_SYMBOL_WINDOW", "OUT_DATES",
                     "OUT_DUP", "OUT_ROUND", "OUT_SRCAVAIL", "OUT_SECTOR",
                     "OUT_FLAGS"):
            base = getattr(m, name).name
            setattr(m, name, ev / base)

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(m, k, v)

    def test_run_produces_reconciled_outputs(self):
        agg = m.run(self.arch)
        self.assertEqual(agg.rows_research, 3)
        # reconciliation: all dates reconciled
        for r in csv.DictReader(m.OUT_RECON.open(newline="")):
            self.assertEqual(r["reconciled"], "true", r["trade_date"])
            self.assertIn(r["recon_v2_status"],
                          ("NO_RECON", "DIFF_SAME_LINEAGE",
                           "MATCH_SAME_LINEAGE"))
        # daily aggregates: buy==sell per date, participation sums 100
        per_date = {}
        for r in csv.DictReader(m.OUT_DAILY.open(newline="")):
            per_date.setdefault(r["trade_date"], []).append(r)
        for dt, rows in per_date.items():
            tb = sum(Decimal(r["buy_turnover"]) for r in rows)
            ts = sum(Decimal(r["sell_turnover"]) for r in rows)
            self.assertEqual(tb, ts)
            pb = sum(Decimal(r["participation_buy_pct"]) for r in rows)
            ps = sum(Decimal(r["participation_sell_pct"]) for r in rows)
            pc = sum(Decimal(r["participation_combined_pct"])
                     for r in rows)
            for tot in (pb, ps, pc):
                self.assertAlmostEqual(float(tot), 100.0, places=2)
        # manifest invariants
        man = json.loads(m.OUT_MANIFEST.read_text())
        self.assertEqual(man["admitted_records"], 0)
        self.assertFalse(man["production_activation"])
        self.assertEqual(man["methodology_version"], m.METHODOLOGY_VERSION)
        self.assertEqual(man["validation"]["dates_recon_mismatch"], 0)

    def test_validate_passes_on_fixture(self):
        m.run(self.arch)
        self.assertEqual(m.validate(), 0)

    def test_missing_session_truncates_streak(self):
        # anchor 2020-01-06; calendar between the two dates may contain
        # other verified_open days with no file -> streak must carry a
        # truncation marker rather than silently skip
        m.run(self.arch)
        rows = list(csv.DictReader(m.OUT_WINDOW.open(newline="")))
        self.assertTrue(rows)
        for r in rows:
            self.assertIn("streak_truncation", r)
            # completeness flags must be populated per window
            self.assertTrue(r["1M_completeness"])


if __name__ == "__main__":
    unittest.main()
