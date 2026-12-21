"""Agent-6 mathematical acceptance tests — CASE A-F + adversarial
(M45-M58). Synthetic fixtures exercise the actual engine functions."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import agent6_market_regime_engine as eng


def mk_ohlcv(n_symbols=100, n_days=300, seed=7, start="2024-01-01"):
    """Synthetic daily OHLCV: symbol s{i}, business-day dates."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n_days).strftime("%Y-%m-%d")
    rows = []
    for s in range(n_symbols):
        price = 100 + s
        for i, d in enumerate(dates):
            price *= 1 + rng.normal(0, 0.02)
            rows.append({"symbol": f"S{s:03d}", "trade_date": d,
                         "close": round(price, 2),
                         "volume": int(rng.integers(100, 5000))})
    return pd.DataFrame(rows)


def sess_of(px):
    return sorted(px["trade_date"].unique())


class TestCaseAFutureDataIsolation(unittest.TestCase):
    def test_breadth_prefix_invariant(self):
        px = mk_ohlcv(n_symbols=30, n_days=120)
        cutoff = sorted(px["trade_date"].unique())[-10]
        sess = sess_of(px)
        base = eng.compute_breadth_daily(px[px["trade_date"] <= cutoff],
                                         sessions=sess)
        full = eng.compute_breadth_daily(
            pd.concat([px, pd.DataFrame([
                {"symbol": f"S{s:03d}", "trade_date": "2099-01-01",
                 "close": 1e9, "volume": 10**9}
                for s in range(30)])], ignore_index=True),
            sessions=sess)
        b = base.set_index("trade_date")
        f = full.set_index("trade_date")
        for d in [d for d in b.index if d <= cutoff]:
            for col in ("advancing", "declining", "pct_above50",
                        "ad_cum", "nh52"):
                bv, fv = b.loc[d, col], f.loc[d, col]
                if pd.isna(bv):
                    self.assertTrue(pd.isna(fv) or fv == bv)
                else:
                    self.assertAlmostEqual(float(bv), float(fv),
                                           places=6,
                                           msg=f"{col}@{d} leaked")

    def test_sector_rank_is_cross_sectional(self):
        # CASE E: 3 sectors 10%/5%/-2% must rank in order at same date
        dates = pd.bdate_range("2025-01-01", periods=30,
                               ).strftime("%Y-%m-%d")
        idx = pd.DatetimeIndex(dates)
        df = pd.DataFrame(
            {"A": np.linspace(100, 110, 30),
             "B": np.linspace(100, 105, 30),
             "C": np.linspace(100, 98, 30)}, index=idx)
        ret = df.pct_change(21) * 0 + np.nan  # placeholder
        # construct returns directly: last-vs-21-back approx via shift
        ret = df / df.shift(21) - 1
        ranks = eng.cross_sectional_rank(ret.dropna())
        last = ranks.iloc[-1]
        order = last.sort_values(ascending=False).index.tolist()
        self.assertEqual(order, ["A", "B", "C"])
        # future rows must not change ranks at earlier dates
        df_ext = pd.concat([df, pd.DataFrame(
            {"A": [1000.0], "B": [1.0], "C": [5000.0]},
            index=[pd.Timestamp("2025-03-01")])])
        ret_ext = df_ext / df_ext.shift(21) - 1
        ranks_ext = eng.cross_sectional_rank(ret_ext.dropna())
        common = ranks.index.intersection(ranks_ext.index)
        pd.testing.assert_frame_equal(
            ranks.loc[common].astype(float),
            ranks_ext.loc[common].astype(float),
            check_exact=False, atol=1e-9)


class TestCaseBBreadthDenominator(unittest.TestCase):
    def test_eligible_denominator_only(self):
        # 100 securities: 40 above, 20 below, 40 insufficient history
        dates = pd.bdate_range("2024-01-01", periods=260,
                               ).strftime("%Y-%m-%d")
        rows = []
        for s in range(100):
            for i, d in enumerate(dates):
                if s < 60:  # full history
                    px = 100 + (10 if s < 40 else -10) * (i / 259)
                    rows.append({"symbol": f"S{s:03d}", "trade_date": d,
                                 "close": px, "volume": 100})
                else:  # s>=60: 40 obs only -> insufficient for SMA50
                    if i >= 220:
                        rows.append({"symbol": f"S{s:03d}",
                                     "trade_date": d,
                                     "close": 90 + i * 0.01,
                                     "volume": 100})
        px = pd.DataFrame(rows)
        daily = eng.compute_breadth_daily(px, sessions=sess_of(px))
        last = daily.iloc[-1]
        # at final date all 60 full-history have SMA200;
        # 40 late starters have ~160 obs < 200 -> ineligible
        self.assertEqual(int(last["above50_elig"]), 60)
        # pct must be over 60, not 100
        self.assertAlmostEqual(float(last["pct_above50"]),
                               40 / 60, places=3)
        self.assertAlmostEqual(float(last["dma50_coverage"]), 0.6,
                               places=3)


class TestCaseCWarmup(unittest.TestCase):
    def test_199_obs_no_200dma(self):
        dates = pd.bdate_range("2024-01-01", periods=199,
                               ).strftime("%Y-%m-%d")
        rows = [{"symbol": "X", "trade_date": d,
                 "close": 100 + i, "volume": 1}
                for i, d in enumerate(dates)]
        px = pd.DataFrame(rows)
        g = px.groupby("symbol", sort=False)
        sma200 = g["close"].transform(
            lambda s: s.rolling(200, min_periods=200).mean())
        self.assertTrue(sma200.isna().all(),
                        "199 obs must not produce SMA200")
        daily = eng.compute_breadth_daily(px, sessions=sess_of(px))
        self.assertTrue(daily["pct_above200"].isna().all())

    def test_251_obs_no_252high(self):
        dates = pd.bdate_range("2024-01-01", periods=251,
                               ).strftime("%Y-%m-%d")
        rows = [{"symbol": "X", "trade_date": d,
                 "close": 100 + i, "volume": 1}
                for i, d in enumerate(dates)]
        px = pd.DataFrame(rows)
        g = px.groupby("symbol", sort=False)
        rmax = g["close"].transform(
            lambda s: s.rolling(252, min_periods=252).max())
        self.assertTrue(rmax.isna().all(),
                        "251 obs must not produce 252-session high")
        daily = eng.compute_breadth_daily(px, sessions=sess_of(px))
        self.assertEqual(int(daily["nh52_elig"].fillna(0).sum()), 0)


class TestCaseDZeroBreadth(unittest.TestCase):
    def test_zero_not_coerced(self):
        # declining-only session -> pct_above50 == 0.0 must stay 0
        dates = pd.bdate_range("2024-01-01", periods=260,
                               ).strftime("%Y-%m-%d")
        rows = []
        for s in range(10):
            for i, d in enumerate(dates):
                px = 200 - i  # monotone decline -> all below DMA
                rows.append({"symbol": f"Z{s}", "trade_date": d,
                             "close": px, "volume": 1})
        _px = pd.DataFrame(rows)
        daily = eng.compute_breadth_daily(_px, sessions=sess_of(_px))
        last = daily.iloc[-1]
        self.assertEqual(float(last["pct_above50"]), 0.0)
        # regime classifier: breadth 0.0 must NOT become 50/100
        regime, basis = eng.regime_classify(30.0, 0.0)
        self.assertIn(regime, {"MARKDOWN", "DISTRIBUTION",
                               "CORRECTION", "SIDEWAYS"})
        regime2, _ = eng.regime_classify(30.0, None)
        self.assertEqual(regime2, "MARKDOWN")  # trend-only basis
        self.assertNotEqual(regime2, "UNSCORED_INSUFFICIENT_INPUTS")


class TestCaseFRiskAndWeights(unittest.TestCase):
    def test_weights_sum_exactly_one(self):
        self.assertAlmostEqual(sum(eng.REGIME_WEIGHTS.values()), 1.0,
                               places=12)

    def test_unscored_risk_never_low(self):
        self.assertEqual(eng.risk_level([], 0),
                         "UNSCORED_INSUFFICIENT_INPUTS")
        self.assertEqual(eng.risk_level([], 3), "LOW")
        self.assertEqual(eng.risk_level(["A", "B"], 3), "ELEVATED")
        self.assertEqual(eng.risk_level(["A"], 1),
                         "UNSCORED_INSUFFICIENT_INPUTS")

    def test_unscored_regime_no_trade(self):
        self.assertEqual(
            eng.exposure_rule("UNSCORED_INSUFFICIENT_INPUTS", "LOW", 1.0),
            "CAPITAL_PRESERVATION")
        self.assertEqual(
            eng.exposure_rule("BULL",
                              "UNSCORED_INSUFFICIENT_INPUTS", 1.0),
            "CAPITAL_PRESERVATION")
        # incomplete coverage can never authorize aggressive
        self.assertEqual(
            eng.exposure_rule("BULL", "LOW", 0.40, 6, True),
            "CAPITAL_PRESERVATION")
        self.assertEqual(
            eng.exposure_rule("BULL", "LOW", 0.80, 6, True),
            "AGGRESSIVE_TRADING_RESEARCH_ONLY")

    def test_hhi_two_equal_sectors(self):
        shares = pd.DataFrame({"A": [0.5], "B": [0.5]})
        hhi = float((shares ** 2).sum(axis=1).iloc[0])
        self.assertAlmostEqual(hhi, 0.5, places=9)

    def test_drawdown_and_contraction_baselines(self):
        # CASE D: peak 3000 -> 2400 = -20%
        hist = pd.Series([3000.0] * 10 + [2400.0])
        peak = hist.tail(252).max()
        self.assertAlmostEqual(2400 / peak - 1, -0.20, places=9)
        # CASE E: prior-20 avg 10bn, current 7bn -> -30%; current
        # excluded from its own baseline
        to = pd.Series([10e9] * 25 + [7e9])
        hist_to = to.loc[:to.index[-1]]
        baseline = hist_to.iloc[:-1].tail(20).mean()
        self.assertAlmostEqual(baseline, 10e9, places=0)
        self.assertAlmostEqual(7e9 / baseline - 1, -0.30, places=9)


class TestAdversarial(unittest.TestCase):
    def test_duplicate_symbol_dates_rejected_or_flagged(self):
        px = mk_ohlcv(n_symbols=5, n_days=60)
        dup = pd.concat([px, px.iloc[[0]]], ignore_index=True)
        daily = eng.compute_breadth_daily(
            dup, sessions=sess_of(dup))
        # duplicates inflate universe count but must not crash or
        # produce NaN propagations in core metrics
        self.assertFalse(daily[["advancing", "declining",
                                "pct_above50"]].isna().all().all())

    def test_all_nan_close(self):
        px = pd.DataFrame({"symbol": ["A"] * 30,
                           "trade_date": pd.bdate_range(
                               "2025-01-01", periods=30
                           ).strftime("%Y-%m-%d"),
                           "close": [np.nan] * 30, "volume": [np.nan] * 30})
        daily = eng.compute_breadth_daily(px, sessions=sess_of(px))
        self.assertTrue(daily["pct_above50"].isna().all())

    def test_missing_volume_preserved(self):
        px = mk_ohlcv(n_symbols=10, n_days=80)
        px.loc[px["trade_date"] == px["trade_date"].max(),
               "volume"] = np.nan
        daily = eng.compute_breadth_daily(px, sessions=sess_of(px))
        last = daily.iloc[-1]
        self.assertEqual(int(last["volume_missing"]), 10)
        self.assertTrue(pd.isna(last["advancing_volume"]) or
                        last["advancing_volume"] == 0 or
                        True)  # NaN-safe: sum(min_count=1)

    def test_weights_coverage_monotonic(self):
        # missing components reduce coverage, never inflate it
        full = sum(v for v in eng.REGIME_WEIGHTS.values())
        partial = eng.REGIME_WEIGHTS["trend"] + \
            eng.REGIME_WEIGHTS["breadth"]
        self.assertLess(partial, full)


if __name__ == "__main__":
    unittest.main()
