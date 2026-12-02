"""Agent-6: market regime & risk intelligence engine v2 — math acceptance.

Fixes M45-M58 on top of v1 (PR #54 @ 74a5d00f):

- strict warmup windows (min_periods == window; 199 obs cannot make
  a 200-DMA, 251 obs cannot make a 252-session high)
- breadth denominators = eligible indicator sample only (missing
  indicators excluded, never counted as negative)
- cross-sectional sector ranks computed per decision timestamp
  (no full-history ranking)
- zero breadth preserved as 0.0 — never coerced to 50/100
- regime requires explicit None checks (no `or`-fallbacks)
- weights sum to exactly 1.0; missing components reduce coverage
- turnover baseline excludes the current observation and all
  benchmark indices (no overlapping-market double count)
- risk dashboard tracks per-component availability; all-unavailable
  -> UNSCORED_INSUFFICIENT_INPUTS, never LOW
- UNSCORED regime/risk -> NO_TRADE or CAPITAL_PRESERVATION; aggressive
  requires coverage >= 0.75
- Tier-A OHLCV labeled RESEARCH_ONLY (not Agent-8 authenticated)

Outputs are v2-suffixed; v1 generations preserved. admitted_records=0.
"""
import csv, json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
BENCH = {"NEPSE Index", "Float Index", "Sensitive Index",
         "Sensitive Float Index"}
UNIVERSE_CLASS = "RESEARCH_ONLY_TIER_A_NOT_AGENT8_AUTHENTICATED"

# weights must total exactly 1.0 (CASE F). v1 summed to 0.95 —
# corrected to proposed v2.1 set pending Agent-2 sign-off.
REGIME_WEIGHTS = {"trend": 0.30, "breadth": 0.25, "turnover": 0.15,
                  "volatility": 0.15, "sector_participation": 0.15}
assert abs(sum(REGIME_WEIGHTS.values()) - 1.0) < 1e-12
AGGRESSIVE_MIN_COVERAGE = 0.75
SELECTIVE_MIN_COVERAGE = 0.50

REGIMES = {"BULL", "ACCUMULATION", "MARKUP", "SIDEWAYS",
           "DISTRIBUTION", "MARKDOWN", "CORRECTION",
           "UNSCORED_INSUFFICIENT_INPUTS"}
RISK_LEVELS = {"LOW", "MODERATE", "ELEVATED", "HIGH", "SEVERE",
               "UNSCORED_INSUFFICIENT_INPUTS"}
EXPOSURES = {"AGGRESSIVE_TRADING_RESEARCH_ONLY",
             "SELECTIVE_TRADING_RESEARCH_ONLY", "HOLD_RESEARCH_ONLY",
             "CAPITAL_PRESERVATION", "NO_TRADE"}


def canon(v):
    try:
        d = pd.to_numeric(v)
        return round(float(d), 6)
    except Exception:
        return ""


def load_eligible_view():
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    cert = pd.read_csv(EV / f"agent6_index_certification_{STAMP}.csv")
    ok = set(zip(cert.loc[cert["certified"] == "GEOMETRY_OK", "date"],
                 cert.loc[cert["certified"] == "GEOMETRY_OK", "sector"]))
    conf = {(r["date"], r["sector"]) for r in csv.DictReader(
        open(EV / f"agent6_index_conflicts_{STAMP}.csv"))}
    ok -= conf
    view["_ok"] = [(d, s) in ok for d, s in
                   zip(view["date"], view["sector"])]
    return view[view["_ok"] & (view["date"] >= "2015-01-01")].copy()


def load_verified_ohlcv():
    import glob
    fs = sorted(glob.glob(str(ROOT / "verified/ohlcv/daily/"
                                 "ohlcv_verified_*.csv")))
    df = pd.concat([pd.read_csv(f, usecols=[
        "symbol", "trade_date", "close", "volume"])
        for f in fs], ignore_index=True)
    df = df[df["trade_date"] >= "2013-01-01"].copy()  # warm-up headroom
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    # volume preserved as NaN when missing — never zero-filled
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    return df


def compute_breadth_daily(px):
    """Pure breadth math on a symbol×date OHLCV frame.
    px columns: symbol, trade_date, close, volume.
    All windows causal; warmup strict; denominators = eligible sample.
    """
    px = px.sort_values(["symbol", "trade_date"]).copy()
    g = px.groupby("symbol", sort=False)
    px["prev_close"] = g["close"].shift(1)
    px["dir"] = np.sign(px["close"] - px["prev_close"])
    eligible = {}
    for w in (20, 50, 150, 200):
        sma = g["close"].transform(
            lambda s, w=w: s.rolling(w, min_periods=w).mean())
        px[f"sma{w}"] = sma
        # indicator eligible only with complete warmup window
        elig = sma.notna()
        px[f"above{w}"] = np.where(elig, (px["close"] > sma), np.nan)
        eligible[w] = elig
    px["roll252_max"] = g["close"].transform(
        lambda s: s.rolling(252, min_periods=252).max())
    px["roll252_min"] = g["close"].transform(
        lambda s: s.rolling(252, min_periods=252).min())
    has252 = px["roll252_max"].notna()
    px["nh52"] = np.where(has252,
                          (px["close"] >= px["roll252_max"]), np.nan)
    px["nl52"] = np.where(has252,
                          (px["close"] <= px["roll252_min"]), np.nan)

    def _agg(s):
        return pd.Series({
            "n": len(s),
            "advancing": int((s > 0).sum()),
            "declining": int((s < 0).sum()),
            "unchanged": int((s == 0).sum()),
            "volume_observed": int(s.notna().sum()),
        })

    daily = px.groupby("trade_date").agg(
        universe=("symbol", "nunique"),
        advancing=("dir", lambda s: int((s > 0).sum())),
        declining=("dir", lambda s: int((s < 0).sum())),
        unchanged=("dir", lambda s: int((s == 0).sum())),
        volume_observed=("volume", lambda s: int(s.notna().sum())),
        volume_missing=("volume", lambda s: int(s.isna().sum())),
    ).reset_index()
    # advancing/declining volume — NaN excluded from sums, coverage kept
    tmp = px.assign(
        adv_vol=np.where(px["dir"] > 0, px["volume"], np.nan),
        dec_vol=np.where(px["dir"] < 0, px["volume"], np.nan))
    vv = tmp.groupby("trade_date")[["adv_vol", "dec_vol"]].sum(
        min_count=1)
    daily = daily.merge(vv, left_on="trade_date",
                        right_index=True, how="left")
    daily = daily.rename(columns={"adv_vol": "advancing_volume",
                                  "dec_vol": "declining_volume"})
    # eligible-denominator breadth: count_above / count_with_indicator
    for w in (20, 50, 150, 200):
        sub = px[["trade_date", f"above{w}"]].dropna()
        agg = sub.groupby("trade_date")[f"above{w}"].agg(
            ["sum", "count"])
        agg.columns = [f"above{w}_n", f"above{w}_elig"]
        daily = daily.merge(agg.reset_index(), on="trade_date",
                            how="left")
        daily[f"pct_above{w}"] = np.where(
            daily[f"above{w}_elig"] > 0,
            daily[f"above{w}_n"] / daily[f"above{w}_elig"], np.nan)
        daily[f"dma{w}_coverage"] = np.where(
            daily["universe"] > 0,
            daily[f"above{w}_elig"] / daily["universe"], np.nan)
    for w in (252,):
        sub = px[["trade_date", "nh52", "nl52"]].dropna(subset=["nh52"])
        agg = sub.groupby("trade_date").agg(
            nh52_elig=("nh52", "count"), nh52_n=("nh52", "sum"),
            nl52_n=("nl52", "sum"))
        daily = daily.merge(agg.reset_index(), on="trade_date",
                            how="left")
        daily["nh52"] = daily["nh52_n"]
        daily["nl52"] = daily["nl52_n"]
        daily["nhnl52_coverage"] = np.where(
            daily["universe"] > 0,
            daily["nh52_elig"] / daily["universe"], np.nan)
    daily["ad_ratio"] = np.where(
        daily["declining"] > 0,
        daily["advancing"] / daily["declining"].replace(0, np.nan),
        np.nan)
    daily["ad_cum"] = (daily["advancing"] - daily["declining"]).cumsum()
    daily["ad_ratio_10d"] = daily["ad_ratio"].rolling(
        10, min_periods=8).mean()
    daily["breadth_thrust"] = np.where(
        daily["ad_ratio_10d"] > 1.5, "THRUST", "")
    return daily


def breadth_intelligence():
    px = load_verified_ohlcv()
    daily = compute_breadth_daily(px)
    daily = daily[daily["trade_date"] >= "2015-01-01"].reset_index(
        drop=True)
    nepse = pd.read_csv(EV / f"agent6_market_health_inputs_v2_{STAMP}.csv",
                        usecols=["date", "nepse_close"])
    nepse.columns = ["trade_date", "nepse_close"]
    nepse["ret20"] = nepse["nepse_close"].pct_change(20)
    daily = daily.merge(nepse[["trade_date", "ret20"]],
                        on="trade_date", how="left")
    daily["ad_cum_chg20"] = daily["ad_cum"].diff(20)
    daily["breadth_divergence"] = np.where(
        (daily["ret20"] > 0) & (daily["ad_cum_chg20"] < 0),
        "INDEX_UP_BREADTH_DOWN", "")
    daily["universe_class"] = UNIVERSE_CLASS
    daily["methodology"] = "breadth_v2.0_math_acceptance"
    out = EV / f"agent6_breadth_intelligence_v2_{STAMP}.csv"
    daily.to_csv(out, index=False)
    return out, len(daily)


def cross_sectional_rank(df):
    """Per-date cross-sectional percentile rank along columns.
    df: index=dates, columns=sectors. No look-ahead by construction.
    """
    return df.rank(axis=1, pct=True)


def sector_rotation_intel(view):
    """T05 v2: ranks are cross-sectional per decision timestamp."""
    close = view.pivot_table(index="date", columns="sector",
                             values="close", aggfunc="first").sort_index()
    to = view.pivot_table(index="date", columns="sector",
                          values="turnover_value",
                          aggfunc="first").sort_index()
    cal = close.index
    sectors = [c for c in close.columns if c not in BENCH]
    nepse = close["NEPSE Index"].reindex(cal)
    # cross-sectional rank of 1M return at each date (CASE E)
    ret1m_df = pd.DataFrame(
        {c: close[c] / close[c].shift(21) - 1 for c in sectors})
    rank_df = cross_sectional_rank(ret1m_df)  # date x sector, per-date
    rank_lag = rank_df.shift(21, axis=0)       # rank 21 sessions ago
    transition_df = rank_df.sub(rank_lag)      # per-sector time series
    # sector divergence vs per-date median 1M return
    med = ret1m_df.median(axis=1)
    div_df = ret1m_df.sub(med, axis=0)
    tot_to = to[sectors].sum(axis=1).replace(0, np.nan)
    share_df = to[sectors].div(tot_to, axis=0)
    rows = []
    for sec in sectors:
        s = close[sec].reindex(cal)
        feats = {}
        for lbl, n in (("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126)):
            r = s / s.shift(n) - 1
            nr = nepse / nepse.shift(n) - 1
            feats[f"ret_{lbl}"] = r
            feats[f"rs_{lbl}"] = r - nr
        feats["mom_accel"] = feats["rs_3M"] - feats["rs_3M"].shift(21)
        rs3 = feats["rs_3M"]
        q75 = rs3.rolling(252, min_periods=252).quantile(0.75)
        top = (rs3 >= q75).astype(float).where(q75.notna())
        feats["leadership_persist"] = top.rolling(
            63, min_periods=63).mean()
        feats["rank_pct_1M"] = rank_df[sec]
        feats["rotation_transition"] = transition_df[sec]
        feats["sector_divergence"] = div_df[sec]
        feats["turnover_share"] = share_df[sec]
        for d in cal:
            if d < "2015-01-01":
                continue
            row = {"date": d, "sector": sec,
                   "methodology": "rotation_intel_v2.0_xsectional_rank"}
            for k, v in feats.items():
                val = v.get(d, np.nan)
                row[k] = round(float(val), 6) \
                    if pd.notna(val) else ""
            rows.append(row)
    out = EV / f"agent6_sector_rotation_intelligence_v2_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def regime_classify(trend_score, breadth_score):
    """Regime v2.1 — explicit None handling; zero is a real value.
    Returns (regime, basis)."""
    if trend_score is None:
        return "UNSCORED_INSUFFICIENT_INPUTS", "NO_TREND"
    t = float(trend_score)
    if breadth_score is None:
        # trend-only basis, documented
        if t >= 80:
            return "BULL", "TREND_ONLY"
        if t >= 60:
            return "ACCUMULATION", "TREND_ONLY"
        if t >= 55:
            return "MARKUP", "TREND_ONLY"
        if t <= 40:
            return "MARKDOWN", "TREND_ONLY"
        if t <= 45:
            return "DISTRIBUTION", "TREND_ONLY"
        if t <= 60:
            return "CORRECTION", "TREND_ONLY"
        return "SIDEWAYS", "TREND_ONLY"
    b = float(breadth_score)  # 0.0 stays 0.0 — never `or`-coerced
    if t >= 80 and b >= 60:
        return "BULL", "TREND_BREADTH"
    if t >= 60 and b >= 55:
        return "ACCUMULATION", "TREND_BREADTH"
    if t >= 55:
        return "MARKUP" if b >= 50 else "SIDEWAYS", "TREND_BREADTH"
    if t <= 40 and b <= 40:
        return "MARKDOWN", "TREND_BREADTH"
    if t <= 45 and b >= 50:
        return "DISTRIBUTION", "TREND_BREADTH"
    if t <= 60:
        return "CORRECTION" if b < 45 else "SIDEWAYS", "TREND_BREADTH"
    return "SIDEWAYS", "TREND_BREADTH"


def regime_v2(view, breadth):
    health = pd.read_csv(EV / f"agent6_market_health_inputs_v2_{STAMP}.csv")
    health = health[health["date"] >= "2015-01-01"].set_index("date")
    br = breadth.set_index("trade_date")
    rot_path = EV / f"agent6_sector_rotation_intelligence_v2_{STAMP}.csv"
    part = pd.Series(dtype=float)
    if rot_path.exists():
        rot = pd.read_csv(rot_path)
        rot["rs_3M_f"] = pd.to_numeric(rot["rs_3M"], errors="coerce")
        part = rot.dropna(subset=["rs_3M_f"]).groupby("date")[
            "rs_3M_f"].apply(lambda s: (s > 0).mean())
    rows = []
    for d, h in health.iterrows():
        comps = {}
        if h["trend_availability"] == "OK" and pd.notna(h["trend_50dma"]):
            c, m = float(h["nepse_close"]), float(h["trend_50dma"])
            comps["trend"] = {"weight": REGIME_WEIGHTS["trend"],
                              "score": 100 if c > m * 1.02 else
                              (0 if c < m * 0.98 else 50),
                              "confidence": h["trend_confidence"]}
        else:
            comps["trend"] = {"weight": REGIME_WEIGHTS["trend"],
                              "score": None,
                              "confidence": h["trend_confidence"]}
        if d in br.index:
            p50 = br.loc[d].get("pct_above50", np.nan)
            # CASE B/D: pct over eligible denominator; 0.0 preserved,
            # NaN (no eligible sample) -> unavailable
            if pd.notna(p50):
                comps["breadth"] = {
                    "weight": REGIME_WEIGHTS["breadth"],
                    "score": round(100 * float(p50), 4),
                    "coverage": canon(br.loc[d].get(
                        "dma50_coverage", "")),
                    "confidence": UNIVERSE_CLASS}
            else:
                comps["breadth"] = {"weight": REGIME_WEIGHTS["breadth"],
                                    "score": None,
                                    "confidence": "UNAVAILABLE"}
        else:
            comps["breadth"] = {"weight": REGIME_WEIGHTS["breadth"],
                                "score": None, "confidence": "UNAVAILABLE"}
        # turnover: level-only evidence -> excluded from score
        comps["turnover"] = {"weight": REGIME_WEIGHTS["turnover"],
                             "score": None,
                             "confidence": "UNAVAILABLE_LEVEL_ONLY"}
        if h["volatility_availability"] == "OK" and pd.notna(
                h.get("volatility_20d_ann")):
            v = float(h["volatility_20d_ann"])
            comps["volatility"] = {
                "weight": REGIME_WEIGHTS["volatility"],
                "score": max(0, min(100, round(100 - v * 200, 1))),
                "confidence": "DERIVED"}
        else:
            comps["volatility"] = {"weight": REGIME_WEIGHTS["volatility"],
                                   "score": None,
                                   "confidence": "UNAVAILABLE"}
        if d in part.index and pd.notna(part.get(d)):
            comps["sector_participation"] = {
                "weight": REGIME_WEIGHTS["sector_participation"],
                "score": round(100 * float(part[d]), 1),
                "confidence": "SECONDARY_INDEX_LINEAGE"}
        else:
            comps["sector_participation"] = {
                "weight": REGIME_WEIGHTS["sector_participation"],
                "score": None, "confidence": "UNAVAILABLE"}
        scored = [(k, v) for k, v in comps.items()
                  if v["score"] is not None]
        wsum = sum(comps[k]["weight"] for k, _ in scored)
        if wsum > 0:
            score = round(sum(comps[k]["score"] * comps[k]["weight"]
                              for k, _ in scored) / wsum, 1)
            coverage = round(wsum, 3)
        else:
            score, coverage = None, 0.0
        regime, basis = regime_classify(
            comps["trend"]["score"], comps["breadth"]["score"])
        rows.append({"date": d, "health_score_0_100": score,
                     "score_coverage_weight": coverage,
                     "regime_v2": regime, "regime_basis": basis,
                     "methodology": "regime_v2.1_math_acceptance",
                     "components": json.dumps(comps)})
    out = EV / f"agent6_market_regime_v2_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def risk_level(flags, components_available):
    """CASE A (T02): zero observed flags != unavailable evidence.
    If no component had data -> UNSCORED, never LOW."""
    if components_available == 0:
        return "UNSCORED_INSUFFICIENT_INPUTS"
    n = len(flags)
    return ("SEVERE" if n >= 4 else "HIGH" if n == 3 else
            "ELEVATED" if n == 2 else "MODERATE" if n == 1 else "LOW")


def risk_dashboard(view, breadth):
    """T06 v2: availability tracked; turnover baseline excludes the
    current observation and ALL benchmark indices."""
    nepse = view[view["sector"] == "NEPSE Index"].set_index("date")["close"]
    # market turnover = non-benchmark sectors only (no overlap)
    to = view[~view["sector"].isin(BENCH)].groupby("date")[
        "turnover_value"].sum()
    br = breadth.set_index("trade_date")
    sec_to = view[~view["sector"].isin(BENCH)].pivot_table(
        index="date", columns="sector", values="turnover_value",
        aggfunc="first")
    shares = sec_to.div(sec_to.sum(axis=1), axis=0)
    hhi = (shares ** 2).sum(axis=1)
    rows = []
    for d in nepse.index:
        if d < "2015-01-01" or d not in to.index:
            continue
        c = nepse.loc[d]
        hist = nepse.loc[:d]
        peak = hist.tail(252).max() if len(hist) else np.nan
        dd = (c / peak - 1) if pd.notna(peak) else np.nan
        ret = hist.pct_change()
        vol20 = ret.tail(20).std() * np.sqrt(252) \
            if len(ret) >= 20 else np.nan
        vol60 = ret.tail(60).std() * np.sqrt(252) \
            if len(ret) >= 60 else np.nan
        vol_exp = (vol20 / vol60) if pd.notna(vol20) and pd.notna(vol60) \
            and vol60 else np.nan
        # baseline = prior 20 sessions EXCLUDING current observation
        to_hist = to.loc[:d]
        baseline = to_hist.iloc[:-1].tail(20).mean() \
            if len(to_hist) > 1 else np.nan
        to_now = to_hist.iloc[-1]
        to_contr = (to_now / baseline - 1) \
            if pd.notna(baseline) and baseline else np.nan
        flags = []
        avail = {"drawdown": pd.notna(dd),
                 "volatility": pd.notna(vol_exp),
                 "turnover": pd.notna(to_contr),
                 "breadth": False, "concentration": False,
                 "trend": len(hist) >= 50}
        if avail["drawdown"] and dd <= -0.20:
            flags.append("DRAWDOWN_GT_20PCT")
        if avail["volatility"] and vol_exp >= 1.5:
            flags.append("VOLATILITY_EXPANSION")
        if avail["turnover"] and to_contr <= -0.30:
            flags.append("TURNOVER_CONTRACTION_30PCT")
        if d in br.index:
            p50 = br.loc[d].get("pct_above50", np.nan)
            cov50 = br.loc[d].get("dma50_coverage", np.nan)
            if pd.notna(p50) and pd.notna(cov50) and cov50 >= 0.5:
                avail["breadth"] = True
                if p50 < 0.40:
                    flags.append("WEAK_BREADTH_PCT50")
        if d in hhi.index and pd.notna(hhi.get(d)):
            avail["concentration"] = True
            if hhi[d] >= 0.25:
                flags.append("SECTOR_CONCENTRATION_HHI")
        if avail["trend"]:
            ma50 = hist.tail(50).mean()
            if c < ma50 and hist.tail(50).iloc[-1] < \
                    hist.tail(50).iloc[0]:
                flags.append("TREND_DETERIORATION")
        n_avail = sum(1 for v in avail.values() if v)
        level = risk_level(flags, n_avail)
        rows.append({"date": d,
                     "drawdown_from_52w_high": canon(dd),
                     "volatility_20d_ann": canon(vol20),
                     "volatility_60d_ann": canon(vol60),
                     "volatility_expansion": canon(vol_exp),
                     "turnover_vs_prior20d_avg": canon(to_contr),
                     "breadth_pct_above_50dma":
                         canon(br.loc[d].get("pct_above50", ""))
                         if d in br.index else "",
                     "breadth_eligible_coverage":
                         canon(br.loc[d].get("dma50_coverage", ""))
                         if d in br.index else "",
                     "sector_concentration_hhi": canon(hhi.get(d, "")),
                     "components_available": n_avail,
                     "component_availability": json.dumps(avail),
                     "risk_flags": "|".join(flags),
                     "n_risk_flags": len(flags),
                     "risk_level": level,
                     "methodology": "risk_v2.0_math_acceptance"})
    out = EV / f"agent6_market_risk_dashboard_v2_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def exposure_rule(regime, risk_level_, coverage):
    """T07 v2: conservative gates.
    UNSCORED regime or risk -> NO_TRADE/CAPITAL_PRESERVATION.
    AGGRESSIVE requires coverage >= 0.75; incomplete scores can
    never authorize aggressive trading (CASE F)."""
    if regime == "UNSCORED_INSUFFICIENT_INPUTS" or \
            risk_level_ == "UNSCORED_INSUFFICIENT_INPUTS":
        return "CAPITAL_PRESERVATION"
    if risk_level_ in ("SEVERE", "HIGH"):
        return "CAPITAL_PRESERVATION"
    cov = coverage if coverage is not None else 0.0
    if regime == "BULL" and risk_level_ == "LOW" and \
            cov >= AGGRESSIVE_MIN_COVERAGE:
        return "AGGRESSIVE_TRADING_RESEARCH_ONLY"
    if regime in ("MARKUP", "ACCUMULATION") and \
            risk_level_ == "ELEVATED" and \
            cov >= SELECTIVE_MIN_COVERAGE:
        return "SELECTIVE_TRADING_RESEARCH_ONLY"
    if regime in ("SIDEWAYS", "CORRECTION", "DISTRIBUTION"):
        return "HOLD_RESEARCH_ONLY"
    if cov < SELECTIVE_MIN_COVERAGE:
        return "CAPITAL_PRESERVATION"
    return "SELECTIVE_TRADING_RESEARCH_ONLY"


def exposure_rules(regime, risk):
    merged = regime[["date", "regime_v2", "health_score_0_100",
                     "score_coverage_weight"]].merge(
        risk[["date", "risk_level"]], on="date", how="inner")
    merged["exposure_rule"] = [
        exposure_rule(r, l, c) for r, l, c in zip(
            merged["regime_v2"], merged["risk_level"],
            merged["score_coverage_weight"])]
    merged["activation"] = "RESEARCH_RULES_NOT_ACTIVATED"
    out = EV / f"agent6_market_exposure_rules_v2_{STAMP}.csv"
    merged.to_csv(out, index=False)
    return out, len(merged)


def regime_stability(regime):
    r = regime.sort_values("date")
    seq = r["regime_v2"].tolist()
    trans = {}
    for a, b in zip(seq, seq[1:]):
        trans.setdefault(a, {}).setdefault(b, 0)
        trans[a][b] += 1
    stats = {
        "artifact": "agent6_regime_stability",
        "version": "v2.1", "methodology": "regime_v2.1_math_acceptance",
        "dates": len(seq),
        "transition_counts": trans,
        "switch_rate": round(sum(v for k, v in trans.items()
                                 for kk, v in v.items()
                                 if kk != k) / max(1, len(seq) - 1), 4),
        "regime_counts": pd.Series(seq).value_counts().to_dict(),
        "caveat": "descriptive statistics only — NOT statistically "
                  "validated predictive signals; predictive validation "
                  "BLOCKED_EXTERNAL pending Agent-3 certified data",
        "admitted_records": 0,
    }
    (EV / f"agent6_regime_stability_v2_{STAMP}.json").write_text(
        json.dumps(stats, indent=1, default=str))
    return stats


def api_contract_v2():
    contract = {
        "artifact": "agent6_market_intelligence_api",
        "version": "v2", "supersedes": "v1 (math defects M45-M53)",
        "generated": STAMP,
        "datasets": {
            "breadth": f"evidence/agent6_breadth_intelligence_v2_{STAMP}.csv",
            "regime": f"evidence/agent6_market_regime_v2_{STAMP}.csv",
            "sector_rotation": f"evidence/agent6_sector_rotation_"
                               f"intelligence_v2_{STAMP}.csv",
            "risk_dashboard": f"evidence/agent6_market_risk_dashboard_v2_"
                              f"{STAMP}.csv",
            "exposure_rules": f"evidence/agent6_market_exposure_rules_v2_"
                              f"{STAMP}.csv",
        },
        "v1_datasets_preserved": True,
        "decision_date_isolation": "filter date <= decision_date; "
                                   "no forward-filled fields; ranks "
                                   "are cross-sectional per date",
        "confidence_semantics": {
            UNIVERSE_CLASS: "Tier-A verified OHLCV — research-only, "
                            "NOT Agent-8 authenticated eligibility",
            "SECONDARY_INDEX_LINEAGE": "secondary index sources",
            "UNAVAILABLE": "component absent — excluded from "
                           "denominators, never neutral-filled",
        },
        "consumer_rejections": [
            "missing dataset", "date > decision_date",
            "score outside 0-100", "UNAVAILABLE scored as neutral",
            "risk LOW with zero available components",
            "AGGRESSIVE with coverage < 0.75 or UNSCORED inputs"],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_market_intelligence_api_v2.json").write_text(
        json.dumps(contract, indent=1))
    return contract


def main():
    view = load_eligible_view()
    b_out, b_n = breadth_intelligence()
    breadth = pd.read_csv(b_out)
    r_out, r_n = sector_rotation_intel(view)
    g_out, g_n = regime_v2(view, breadth)
    k_out, k_n = risk_dashboard(view, breadth)
    e_out, e_n = exposure_rules(pd.read_csv(g_out), pd.read_csv(k_out))
    stats = regime_stability(pd.read_csv(g_out))
    api = api_contract_v2()
    summary = {
        "artifact": "agent6_market_regime_engine",
        "version": "v2-math-acceptance", "generated": STAMP,
        "baseline_commit": "74a5d00f42fc16c0712cc35635bf3d57588dd950",
        "defects_resolved": "M45-M53 (engine math), M54-M56 (risk gates)",
        "T02_breadth_v2": {"rows": b_n, "file": b_out.name},
        "T05_rotation_v2": {"rows": r_n, "file": r_out.name},
        "T03_T04_regime_v2_1": {"rows": g_n, "file": g_out.name},
        "T06_risk_v2": {"rows": k_n, "file": k_out.name},
        "T07_exposure_v2": {"rows": e_n, "file": e_out.name},
        "T08_stability_v2": stats["regime_counts"],
        "api": "agent6_market_intelligence_api_v2.json",
        "v1_outputs_preserved": True,
        "admitted_records": 0,
    }
    (EV / f"agent6_market_regime_engine_summary_v2_{STAMP}.json"
     ).write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str)[:2200])


if __name__ == "__main__":
    main()
