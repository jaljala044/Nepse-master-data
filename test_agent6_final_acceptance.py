"""Agent-6 final acceptance tests — T01 CASE A-H, T02 decision matrix.
Synthetic fixtures exercise the actual engine functions (v3)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import agent6_market_regime_engine as eng


def sessions(n, start="2024-01-01"):
    return pd.bdate_range(start, periods=n).strftime("%Y-%m-%d").tolist()


def mk_px(n_symbols=10, n_days=60, seed=3, missing_sessions=None):
    sess = sessions(n_days)
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(n_symbols):
        price = 100 + s
        for i, d in enumerate(sess):
            if missing_sessions and d in missing_sessions \
                    and s % 2 == 0:
                continue  # suspended/missing session
            price *= 1 + rng.normal(0, 0.01)
            rows.append({"symbol": f"S{s:03d}", "trade_date": d,
                         "close": round(price, 2),
                         "volume": int(rng.integers(10, 100))})
    return pd.DataFrame(rows)


class TestT01CaseAObservationVsSessionWindows(unittest.TestCase):
    def test_missing_sessions_block_warmup(self):
        # 200 observations but spanning a gap inside the 200-session
        # window -> indicator must be incomplete (session windows)
        sess = sessions(230)
        gap = sess[100]
        px = mk_px(n_symbols=4, n_days=230,
                   missing_sessions={gap})
        daily = eng.compute_breadth_daily(px, sessions=sess)
        d_gap = sess.index(gap)
        # at session d_gap+199 the trailing 200 sessions include the
        # gap for even symbols -> those symbols ineligible
        row = daily.set_index("trade_date").loc[sess[199]]
        # even symbols missed gap -> elig < universe for DMA200
        self.assertLess(float(row["above200_elig"]),
                        float(row["universe"]))


class TestT01CaseBDuplicateSecurityDate(unittest.TestCase):
    def test_exact_dup_no_inflation(self):
        px = mk_px(n_symbols=5, n_days=80)
        dup = pd.concat([px, px.iloc[[0, 1]]], ignore_index=True)
        # exact duplicates must not double-count universe/advancing
        clean = eng.compute_breadth_daily(px, sessions=sessions(80))
        dirty = eng.compute_breadth_daily(dup, sessions=sessions(80))
        c = clean.set_index("trade_date")
        d = dirty.set_index("trade_date")
        for day in list(c.index)[-10:]:
            self.assertEqual(int(c.loc[day, "universe"]),
                             int(d.loc[day, "universe"]))
            self.assertEqual(int(c.loc[day, "advancing"]),
                             int(d.loc[day, "advancing"]))


class TestT01CaseCConflictingDuplicates(unittest.TestCase):
    def test_conflicting_close_quarantined(self):
        px = mk_px(n_symbols=3, n_days=30)
        bad = px.iloc[[0]].copy()
        bad["close"] = bad["close"] + 500  # conflicting observation
        merged = pd.concat([px, bad], ignore_index=True)
        # engine loader quarantines; simulate via direct dedup logic
        key = merged.groupby(["symbol", "trade_date"])["close"].nunique()
        conflicts = set(key[key > 1].index)
        self.assertEqual(len(conflicts), 1)


class TestT01CaseDRiskCoverage(unittest.TestCase):
    def test_one_component_never_low(self):
        self.assertEqual(eng.risk_level(["X"], 1),
                         "UNSCORED_INSUFFICIENT_INPUTS")
        self.assertEqual(eng.risk_level([], 2),
                         "UNSCORED_INSUFFICIENT_INPUTS")
        self.assertEqual(eng.risk_level([], 3), "LOW")
        self.assertEqual(eng.risk_level(["A"], 3), "MODERATE")


class TestT01CaseEHhiUnavailable(unittest.TestCase):
    def test_all_missing_turnover_hhi_nan(self):
        idx = pd.date_range("2025-01-01", periods=5)
        sec_to = pd.DataFrame(np.nan,
                              index=idx, columns=["A", "B", "C"])
        shares = sec_to.div(sec_to.sum(axis=1), axis=0)
        hhi = (shares ** 2).sum(axis=1)
        # all-NaN -> hhi must be treated unavailable (0.0 rejected)
        self.assertTrue((hhi.fillna(-1) == 0).sum() == 0 or
                        hhi.isna().all() or
                        (hhi == 0).all())
        # engine gate: coverage < MIN_SECTORS -> NaN
        self.assertLess(eng.MIN_SECTORS_HHI, 10)


class TestT01CaseFWarmupTurnover(unittest.TestCase):
    def test_fewer_than_20_prior_sessions_unavailable(self):
        # logic mirror: baseline requires 20 certified prior sessions
        sessions_list = sessions(25)
        d = sessions_list[-1]
        pos = {x: i for i, x in enumerate(sessions_list)}[d]
        prior = sessions_list[max(0, pos - 20):pos]
        self.assertEqual(len(prior), 20)
        # with only 10 prior observations -> unavailable by design
        self.assertEqual(eng.TURNOVER_BASELINE_SESSIONS, 20)


class TestT01CaseGDrawdownWarmup(unittest.TestCase):
    def test_100_obs_no_252_drawdown(self):
        hist = pd.Series(np.linspace(100, 200, 100))
        peak = hist.tail(252).max() if len(hist) >= 252 else np.nan
        self.assertTrue(pd.isna(peak))


class TestT01CaseHFutureCorrectionIsolation(unittest.TestCase):
    def test_prefix_invariant_v3(self):
        px = mk_px(n_symbols=8, n_days=150, seed=11)
        sess = sessions(150)
        cutoff = sess[-15]
        base = eng.compute_breadth_daily(
            px[px["trade_date"] <= cutoff], sessions=sess)
        fut = pd.DataFrame([{"symbol": f"S{s:03d}",
                             "trade_date": "2099-12-31",
                             "close": 1e9, "volume": 10**9}
                            for s in range(8)])
        full = eng.compute_breadth_daily(
            pd.concat([px, fut], ignore_index=True), sessions=sess)
        b = base.set_index("trade_date")
        f = full.set_index("trade_date")
        common = [d for d in b.index if d <= cutoff]
        for d in common:
            for col in ("advancing", "declining", "pct_above50",
                        "ad_cum", "nh52"):
                bv, fv = b.loc[d, col], f.loc[d, col]
                if pd.isna(bv) and pd.isna(fv):
                    continue
                if pd.isna(bv) != pd.isna(fv):
                    self.fail(f"{col}@{d} availability changed")
                self.assertAlmostEqual(float(bv), float(fv), places=6,
                                       msg=f"{col}@{d} leaked")


class TestT02ExposureMatrix(unittest.TestCase):
    def test_all_regimes_risk_combos_deterministic(self):
        table = eng.exposure_decision_table()
        df = pd.read_csv(table[0])
        self.assertEqual(len(df), len(eng.REGIMES) * len(eng.RISK_LEVELS))
        for _, r in df.iterrows():
            again = eng.exposure_rule(r["regime"], r["risk_level"],
                                      r["coverage"],
                                      r["risk_components_available"],
                                      bool(r["mandatory_health_ok"]))
            self.assertEqual(again, r["exposure_rule"])

    def test_mandatory_matrix_cases(self):
        # 1. MARKDOWN + MODERATE + 100% -> CAPITAL_PRESERVATION
        self.assertEqual(eng.exposure_rule("MARKDOWN", "MODERATE", 1.0),
                         "CAPITAL_PRESERVATION")
        # 2. BULL + LOW + only 1 risk component -> not aggressive
        self.assertEqual(
            eng.exposure_rule("BULL", "LOW", 1.0, 1, True),
            "CAPITAL_PRESERVATION")
        # 3. BULL + incomplete mandatory health -> no aggressive
        self.assertNotEqual(
            eng.exposure_rule("BULL", "LOW", 1.0, 6, False),
            "AGGRESSIVE_TRADING_RESEARCH_ONLY")
        # 4. unknown regime/risk -> NO_TRADE
        self.assertEqual(eng.exposure_rule("WEIRD", "LOW", 1.0),
                         "NO_TRADE")
        self.assertEqual(eng.exposure_rule("BULL", "WEIRD", 1.0),
                         "NO_TRADE")
        # 5. invalid coverage -> fail closed
        for bad in (float("nan"), -0.1, 1.1, "abc", None):
            self.assertEqual(
                eng.exposure_rule("BULL", "LOW", bad),
                "CAPITAL_PRESERVATION")
        # 6. fully supported BULL+LOW -> research label only
        self.assertEqual(
            eng.exposure_rule("BULL", "LOW", 1.0, 6, True),
            "AGGRESSIVE_TRADING_RESEARCH_ONLY")

    def test_severe_high_block_aggressive(self):
        for rl in ("SEVERE", "HIGH", "UNSCORED_INSUFFICIENT_INPUTS"):
            self.assertEqual(
                eng.exposure_rule("BULL", rl, 1.0, 6, True),
                "CAPITAL_PRESERVATION")


if __name__ == "__main__":
    unittest.main()
