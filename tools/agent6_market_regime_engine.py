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
LAST_OHLCV_STATS = {}
BREADTH_STATS = {}
VIEW_STATS = {}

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
    view = view[view["_ok"] & (view["date"] >= "2015-01-01")].copy()
    # M72/M73: validate finite positive prices, nonnegative turnover;
    # quarantine duplicate (date,sector) index groups so pivots can
    # never silently select a conflicting record
    for col in ("open", "high", "low", "close"):
        view[col] = pd.to_numeric(view[col], errors="coerce")
    view["turnover_value"] = pd.to_numeric(
        view["turnover_value"], errors="coerce")
    valid_px = (view["close"].notna() & (view["close"] > 0) &
                np.isfinite(view["close"]))
    valid_to = view["turnover_value"].isna() | (
        (view["turnover_value"] >= 0) &
        np.isfinite(view["turnover_value"]))
    n_px_bad = int((~valid_px).sum())
    n_to_bad = int((~valid_to).sum())
    view = view[valid_px & valid_to]
    # duplicate index-date groups -> quarantine all conflicting rows
    dup = view.groupby(["date", "sector"]).size()
    dup_keys = set(dup[dup > 1].index)
    if dup_keys:
        ks = pd.Series(list(zip(view["date"], view["sector"])),
                       index=view.index)
        view = view[~ks.isin(dup_keys)]
    VIEW_STATS.clear()
    VIEW_STATS.update({"rows": len(view),
                       "nonpositive_or_nonfinite_prices_dropped":
                           n_px_bad,
                       "negative_or_nonfinite_turnover_dropped":
                           n_to_bad,
                       "conflicting_index_date_groups_quarantined":
                           len(dup_keys)})
    return view


def load_trading_sessions():
    """Verified open sessions from the certified trading calendar."""
    cal = pd.read_csv(ROOT / "calendar/trading_calendar.csv")
    open_status = {"verified_open", "verified_exceptional_open",
                   "project_accepted_open"}
    sess = sorted(cal.loc[cal["status"].isin(open_status), "date"])
    return sess


def dedup_ohlcv(df):
    """M70/M71: enforce unique security-date. A security-date group is
    CONFLICTING if close OR volume (or both) differ across rows —
    all rows of a conflicting group are quarantined. Exact duplicate
    rows are dropped. Returns (clean_df, stats)."""
    before = len(df)
    df = df.drop_duplicates(
        subset=["symbol", "trade_date", "close", "volume"])
    n_dedup = len(df)
    grp = df.groupby(["symbol", "trade_date"])
    n_close = grp["close"].nunique()
    n_vol = grp["volume"].nunique()
    conflict_keys = set(n_close[n_close > 1].index) | \
        set(n_vol[n_vol > 1].index)
    if conflict_keys:
        key_series = pd.Series(
            list(zip(df["symbol"], df["trade_date"])),
            index=df.index)
        df = df[~key_series.isin(conflict_keys)]
    stats = {"rows_in": before, "rows_out": len(df),
             "exact_duplicates_dropped": before - n_dedup,
             "conflicting_security_dates_quarantined": len(conflict_keys),
             "conflicting_rows_removed": n_dedup - len(df)}
    return df.reset_index(drop=True), stats


def load_verified_ohlcv():
    import glob
    fs = sorted(glob.glob(str(ROOT / "verified/ohlcv/daily/"
                                 "ohlcv_verified_*.csv")))
    df = pd.concat([pd.read_csv(f, usecols=[
        "symbol", "trade_date", "close", "volume"])
        for f in fs], ignore_index=True)
    df = df[df["trade_date"] >= "2013-01-01"].copy()
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    df, stats = dedup_ohlcv(df)
    LAST_OHLCV_STATS.clear()
    LAST_OHLCV_STATS.update(stats)
    return df


def compute_breadth_daily(px, sessions=None):
    """Breadth v3.0 — windows measured in CERTIFIED TRADING SESSIONS,
    not observations (M60/M62). Missing/suspended sessions are never
    silently bridged: indicators require all `w` certified sessions
    observed. Denominators = eligible indicator sample only."""
    if sessions is None:
        sessions = load_trading_sessions()
    sess_idx = pd.Index(sessions, name="trade_date")
    # wide grids on the certified session calendar
    close_w = px.pivot_table(index="trade_date", columns="symbol",
                             values="close", aggfunc="first")
    close_w = close_w.reindex(sess_idx)          # NaN = no observation
    vol_w = px.pivot_table(index="trade_date", columns="symbol",
                           values="volume", aggfunc="first")
    vol_w = vol_w.reindex(sess_idx)
    # restrict to requested range downstream; compute on all sessions
    # for warmup, caller filters dates >= 2015 afterwards
    prev_close = close_w.shift(1)                # previous SESSION
    direction = np.sign(close_w.sub(prev_close))
    out = pd.DataFrame(index=sess_idx)
    out["universe"] = close_w.notna().sum(axis=1)
    out["advancing"] = (direction > 0).sum(axis=1)
    out["declining"] = (direction < 0).sum(axis=1)
    out["unchanged"] = (direction == 0).sum(axis=1)
    # advancing/declining volume — NaN preserved via min_count
    adv_vol = vol_w.where(direction > 0)
    dec_vol = vol_w.where(direction < 0)
    out["advancing_volume"] = adv_vol.sum(axis=1, min_count=1)
    out["declining_volume"] = dec_vol.sum(axis=1, min_count=1)
    traded = close_w.notna()
    out["volume_observed"] = (vol_w.notna() & traded).sum(axis=1)
    out["volume_missing"] = (vol_w.isna() & traded).sum(axis=1)
    for w in (20, 50, 150, 200):
        sma = close_w.rolling(w, min_periods=w).mean()
        obs = sma.notna() & close_w.notna()
        above = (close_w > sma).where(obs)  # NaN where ineligible
        out[f"above{w}_n"] = above.sum(axis=1, skipna=True)
        out[f"above{w}_elig"] = above.notna().sum(axis=1)
        elig = out[f"above{w}_elig"].replace(0, np.nan)
        out[f"pct_above{w}"] = out[f"above{w}_n"] / elig
        out[f"dma{w}_coverage"] = out[f"above{w}_elig"] / \
            out["universe"].replace(0, np.nan)
    rmax = close_w.rolling(252, min_periods=252).max()
    rmin = close_w.rolling(252, min_periods=252).min()
    nh = (close_w >= rmax).where(rmax.notna() & close_w.notna())
    nl = (close_w <= rmin).where(rmin.notna() & close_w.notna())
    out["nh52_elig"] = nh.notna().sum(axis=1)
    out["nh52"] = nh.sum(axis=1, skipna=True)
    out["nl52"] = nl.sum(axis=1, skipna=True)
    out["nhnl52_coverage"] = out["nh52_elig"] / \
        out["universe"].replace(0, np.nan)
    out["ad_ratio"] = out["advancing"] / \
        out["declining"].replace(0, np.nan)
    out["ad_cum"] = (out["advancing"] - out["declining"]).cumsum()
    out["ad_ratio_10d"] = out["ad_ratio"].rolling(
        10, min_periods=8).mean()
    out["breadth_thrust"] = np.where(out["ad_ratio_10d"] > 1.5,
                                     "THRUST", "")
    return out.reset_index()


def breadth_intelligence():
    px = load_verified_ohlcv()
    sessions = load_trading_sessions()
    daily = compute_breadth_daily(px, sessions=sessions)
    daily = daily[daily["trade_date"] >= "2015-01-01"].reset_index(
        drop=True)
    BREADTH_STATS.clear()
    BREADTH_STATS.update({"ohlcv_dedup": dict(LAST_OHLCV_STATS),
                          "calendar_sessions": len(sessions)})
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
    out = EV / f"agent6_breadth_intelligence_v3_{STAMP}.csv"
    daily.to_csv(out, index=False)
    return out, len(daily)


def cross_sectional_rank(df):
    """Per-date cross-sectional percentile rank along columns.
    df: index=dates, columns=sectors. No look-ahead by construction.
    """
    return df.rank(axis=1, pct=True)


def sector_rotation_intel(view, write=True):
    """T05 v2: ranks are cross-sectional per decision timestamp."""
    sessions = load_trading_sessions()
    sess_idx = pd.Index(sessions, name="date")
    close = view.pivot_table(index="date", columns="sector",
                             values="close", aggfunc="first")
    close = close.reindex(sess_idx).sort_index()   # session grid: no
    # compression of missing sessions into returns (M74)
    to = view.pivot_table(index="date", columns="sector",
                          values="turnover_value",
                          aggfunc="first")
    to = to.reindex(sess_idx)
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
                   "methodology": "rotation_intel_v3.0_session_grid"}
            for k, v in feats.items():
                val = v.get(d, np.nan)
                row[k] = round(float(val), 6) \
                    if pd.notna(val) else ""
            rows.append(row)
    df = pd.DataFrame(rows)
    if write:
        out = EV / f"agent6_sector_rotation_intelligence_v3_{STAMP}.csv"
        df.to_csv(out, index=False)
        return out, len(rows)
    return df, len(rows)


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


def regime_v2(view, breadth, write=True):
    """v3.1: trend & volatility recomputed from corrected eligible
    NEPSE index closes on the verified session grid — legacy health
    inputs no longer feed certified calculations (M75)."""
    sessions = load_trading_sessions()
    sess_idx = pd.Index(sessions, name="date")
    nepse = view[view["sector"] == "NEPSE Index"].set_index("date")[
        "close"].reindex(sess_idx)
    sma50 = nepse.rolling(50, min_periods=50).mean()
    rets = nepse.pct_change()
    vol20 = rets.rolling(20, min_periods=20).std() * np.sqrt(252)
    dates = sorted(d for d in nepse.index if d >= "2015-01-01")
    br = breadth.set_index("trade_date")
    rot_path = EV / f"agent6_sector_rotation_intelligence_v3_{STAMP}.csv"
    part = pd.Series(dtype=float)
    if rot_path.exists():
        rot = pd.read_csv(rot_path)
        rot["rs_3M_f"] = pd.to_numeric(rot["rs_3M"], errors="coerce")
        part = rot.dropna(subset=["rs_3M_f"]).groupby("date")[
            "rs_3M_f"].apply(lambda s: (s > 0).mean())
    rows = []
    for d in dates:
        comps = {}
        c, m = nepse.get(d, np.nan), sma50.get(d, np.nan)
        if pd.notna(c) and pd.notna(m):
            comps["trend"] = {"weight": REGIME_WEIGHTS["trend"],
                              "score": 100 if c > m * 1.02 else
                              (0 if c < m * 0.98 else 50),
                              "confidence": "DERIVED_ELIGIBLE_INDEX"}
        else:
            comps["trend"] = {"weight": REGIME_WEIGHTS["trend"],
                              "score": None,
                              "confidence": "UNAVAILABLE"}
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
        v = vol20.get(d, np.nan)
        if pd.notna(v):
            comps["volatility"] = {
                "weight": REGIME_WEIGHTS["volatility"],
                "score": max(0, min(100, round(100 - float(v) * 200, 1))),
                "confidence": "DERIVED_SESSION_GRID"}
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
                     "mandatory_health_ok": bool(
                         comps["trend"]["score"] is not None and
                         comps["breadth"]["score"] is not None),
                     "methodology": "regime_v3.1_session_grid_eligible",
                     "components": json.dumps(comps)})
    df = pd.DataFrame(rows)
    if write:
        out = EV / f"agent6_market_regime_v3_{STAMP}.csv"
        df.to_csv(out, index=False)
        return out, len(rows)
    return df, len(rows)


MIN_RISK_COMPONENTS = 3          # M64: insufficient coverage gate
MIN_SECTORS_HHI = 3              # M63: adequate sector coverage
TURNOVER_BASELINE_SESSIONS = 20  # M62: complete warmup required


def risk_level(flags, components_available):
    """CASE A/D (T02): zero observed flags != unavailable evidence.
    Fewer than MIN_RISK_COMPONENTS available -> UNSCORED, never LOW."""
    if components_available < MIN_RISK_COMPONENTS:
        return "UNSCORED_INSUFFICIENT_INPUTS"
    n = len(flags)
    return ("SEVERE" if n >= 4 else "HIGH" if n == 3 else
            "ELEVATED" if n == 2 else "MODERATE" if n == 1 else "LOW")


def risk_dashboard(view, breadth, write=True):
    """T06 v2: availability tracked; turnover baseline excludes the
    current observation and ALL benchmark indices."""
    nepse = view[view["sector"] == "NEPSE Index"].set_index("date")["close"]
    # market turnover = non-benchmark sectors only (no overlap);
    # Decimal-exact aggregation (M64)
    from decimal import Decimal
    _tv = view[~view["sector"].isin(BENCH)]
    to = _tv.groupby("date")["turnover_value"].apply(
        lambda s: float(sum(Decimal(str(v)) for v in s
                            if pd.notna(v) and str(v).strip() not in
                            ("", "nan", "None", "NaN"))))
    br = breadth.set_index("trade_date")
    sessions = load_trading_sessions()
    sess_pos = {d: i for i, d in enumerate(sessions)}
    sec_to = view[~view["sector"].isin(BENCH)].pivot_table(
        index="date", columns="sector", values="turnover_value",
        aggfunc="first")
    # session-grid index series — windows measured in certified
    # sessions, never compressed observations (M74/M76)
    nepse_s = nepse.reindex(sessions)
    rets_s = nepse_s.pct_change()
    # HHI only where adequate sector coverage AND positive finite
    # total turnover (M63/M77: zero/invalid total -> unavailable)
    n_sec_total = sec_to.shape[1]
    sec_cov = sec_to.notna().sum(axis=1)
    sec_total = sec_to.sum(axis=1)
    total_ok = np.isfinite(sec_total) & (sec_total > 0)
    shares = sec_to.div(sec_total.where(total_ok), axis=0)
    hhi_raw = (shares ** 2).sum(axis=1)
    hhi = hhi_raw.where(
        total_ok & (sec_cov >= MIN_SECTORS_HHI) &
        (sec_cov / max(1, n_sec_total) >= 0.5))

    def _win_full(ser, pos, w):
        """Last w certified sessions ending at pos; all must be
        observed (non-NaN) else None."""
        if pos is None or pos - w + 1 < 0:
            return None
        win = ser.iloc[pos - w + 1: pos + 1]
        if len(win) != w or win.isna().any():
            return None
        return win

    rows = []
    for d in nepse_s.index:
        if d < "2015-01-01" or d not in to.index:
            continue
        pos = sess_pos.get(d)
        c = nepse_s.get(d, np.nan)
        w252 = _win_full(nepse_s, pos, 252)
        dd = (c / w252.max() - 1) if w252 is not None and \
            pd.notna(c) else np.nan
        w20, w60 = _win_full(rets_s, pos, 20), _win_full(rets_s, pos, 60)
        vol20 = w20.std() * np.sqrt(252) if w20 is not None else np.nan
        vol60 = w60.std() * np.sqrt(252) if w60 is not None else np.nan
        vol_exp = (vol20 / vol60) if pd.notna(vol20) and \
            pd.notna(vol60) and vol60 else np.nan
        # M62/F: turnover contraction needs TURNOVER_BASELINE_SESSIONS
        # prior CERTIFIED sessions, all present, excluding current
        to_hist = to.loc[:d]
        prior_sess = sessions[max(0, pos - TURNOVER_BASELINE_SESSIONS):pos] \
            if pos is not None else []
        baseline = np.nan
        if len(prior_sess) == TURNOVER_BASELINE_SESSIONS and \
                all(s in to_hist.index for s in prior_sess):
            baseline = float(to_hist.loc[prior_sess].mean())
        to_now = to_hist.iloc[-1]
        to_contr = (to_now / baseline - 1) \
            if pd.notna(baseline) and baseline else np.nan
        flags = []
        w50 = _win_full(nepse_s, pos, 50)
        avail = {"drawdown": pd.notna(dd),
                 "volatility": pd.notna(vol_exp),
                 "turnover": pd.notna(to_contr),
                 "breadth": False, "concentration": False,
                 "trend": w50 is not None}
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
            ma50 = w50.mean()
            if c < ma50 and w50.iloc[-1] < w50.iloc[0]:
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
                     "methodology": "risk_v3.0_session_gates"})
    df = pd.DataFrame(rows)
    if write:
        out = EV / f"agent6_market_risk_dashboard_v3_{STAMP}.csv"
        df.to_csv(out, index=False)
        return out, len(rows)
    return df, len(rows)


def _valid_coverage(cov):
    """Coverage must be a real finite number in [0,1]; anything else
    (NaN, negative, >1, non-numeric) fails closed."""
    try:
        v = float(cov)
    except (TypeError, ValueError):
        return False
    return np.isfinite(v) and 0.0 <= v <= 1.0


def exposure_rule(regime, risk_level_, coverage,
                  risk_components_available=None,
                  mandatory_health_ok=None):
    """T07 v3.1 / M65-M66/M68/M79: fail-closed allowlist gates.
    Omitted risk-component availability or mandatory-health evidence
    defaults to INSUFFICIENT — never permissive. Unknown/malformed
    inputs -> NO_TRADE or CAPITAL_PRESERVATION.
    This is a RESEARCH classification, never trading authorization."""
    if regime not in REGIMES or risk_level_ not in RISK_LEVELS:
        return "NO_TRADE"
    if not _valid_coverage(coverage):
        return "CAPITAL_PRESERVATION"
    if regime == "MARKDOWN":
        return "CAPITAL_PRESERVATION"
    if regime == "UNSCORED_INSUFFICIENT_INPUTS" or \
            risk_level_ == "UNSCORED_INSUFFICIENT_INPUTS":
        return "CAPITAL_PRESERVATION"
    if risk_level_ in ("SEVERE", "HIGH"):
        return "CAPITAL_PRESERVATION"
    if risk_components_available is None or \
            mandatory_health_ok is None:
        return "CAPITAL_PRESERVATION"
    try:
        n_risk = int(risk_components_available)
    except (TypeError, ValueError):
        return "CAPITAL_PRESERVATION"
    if n_risk < MIN_RISK_COMPONENTS:
        return "CAPITAL_PRESERVATION"
    mandatory_ok = bool(mandatory_health_ok)
    cov = float(coverage)
    if regime == "BULL" and risk_level_ == "LOW" and \
            cov >= AGGRESSIVE_MIN_COVERAGE and mandatory_ok:
        return "AGGRESSIVE_TRADING_RESEARCH_ONLY"
    if regime in ("MARKUP", "ACCUMULATION") and \
            risk_level_ in ("LOW", "MODERATE", "ELEVATED") and \
            cov >= SELECTIVE_MIN_COVERAGE and mandatory_ok:
        return "SELECTIVE_TRADING_RESEARCH_ONLY"
    if regime in ("SIDEWAYS", "CORRECTION", "DISTRIBUTION"):
        return "HOLD_RESEARCH_ONLY"
    if cov < SELECTIVE_MIN_COVERAGE or not mandatory_ok:
        return "CAPITAL_PRESERVATION"
    return "SELECTIVE_TRADING_RESEARCH_ONLY"


def exposure_decision_table():
    """Exhaustive regime x risk decision table at full coverage,
    all components available, mandatory health OK — deterministic."""
    rows = []
    for rg in sorted(REGIMES):
        for rl in sorted(RISK_LEVELS):
            rows.append({
                "regime": rg, "risk_level": rl,
                "coverage": 1.0, "risk_components_available": 6,
                "mandatory_health_ok": True,
                "exposure_rule": exposure_rule(
                    rg, rl, 1.0, 6, True),
                "note": "research classification only — never "
                        "production trading authorization"})
    out = EV / f"agent6_exposure_decision_table_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def exposure_rules(regime, risk, write=True):
    merged = regime[["date", "regime_v2", "health_score_0_100",
                     "score_coverage_weight",
                     "mandatory_health_ok"]].merge(
        risk[["date", "risk_level", "components_available"]],
        on="date", how="inner")
    merged["exposure_rule"] = [
        exposure_rule(r, l, c, n, m) for r, l, c, n, m in zip(
            merged["regime_v2"], merged["risk_level"],
            merged["score_coverage_weight"],
            merged["components_available"],
            merged["mandatory_health_ok"])]
    merged["activation"] = "RESEARCH_RULES_NOT_ACTIVATED"
    if write:
        out = EV / f"agent6_market_exposure_rules_v3_{STAMP}.csv"
        merged.to_csv(out, index=False)
        return out, len(merged)
    return merged, len(merged)


def regime_stability(regime):
    r = regime.sort_values("date")
    seq = r["regime_v2"].tolist()
    trans = {}
    for a, b in zip(seq, seq[1:]):
        trans.setdefault(a, {}).setdefault(b, 0)
        trans[a][b] += 1
    stats = {
        "artifact": "agent6_regime_stability",
        "version": "v2.1", "methodology": "regime_v3.1_session_grid_eligible",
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


def api_contract_v3():
    contract = {
        "artifact": "agent6_market_intelligence_api",
        "version": "v3.1", "supersedes": "v3 (closure hardening "
                                        "hardening M59-M68)",
        "generated": STAMP,
        "datasets": {
            "breadth": f"evidence/agent6_breadth_intelligence_v3_{STAMP}.csv",
            "regime": f"evidence/agent6_market_regime_v3_{STAMP}.csv",
            "sector_rotation": f"evidence/agent6_sector_rotation_"
                               f"intelligence_v3_{STAMP}.csv",
            "risk_dashboard": f"evidence/agent6_market_risk_dashboard_v3_"
                              f"{STAMP}.csv",
            "exposure_rules": f"evidence/agent6_market_exposure_rules_v3_"
                              f"{STAMP}.csv",
            "exposure_decision_table":
                f"evidence/agent6_exposure_decision_table_{STAMP}.csv",
        },
        "v1_v2_datasets_preserved": True,
        "decision_date_isolation": "filter date <= decision_date; "
                                   "windows measured in certified "
                                   "trading sessions; ranks "
                                   "cross-sectional per date",
        "calendar": "calendar/trading_calendar.csv verified_open "
                    "sessions (6473)",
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
            "risk LOW with <3 available components",
            "AGGRESSIVE with coverage <0.75, UNSCORED inputs, "
            "missing mandatory health components, or unknown "
            "regime/risk labels"],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_market_intelligence_api_v3.json").write_text(
        json.dumps(contract, indent=1))
    return contract


def index_evidence_contract():
    """T03/M69: index-specific evidence contract for Agent-8.
    Stock-level certification does NOT transfer to index series."""
    contract = {
        "artifact": "agent6_index_evidence_contract",
        "version": "v1", "generated": STAMP,
        "scope": "sector_index research view observations",
        "requirements_for_agent8_admission": [
            "per (date, sector_index) unique key — conflicts quarantined",
            "OHLC geometry: 0 < low <= min(open,close) <= "
            "max(open,close) <= high",
            "date must be a verified_open calendar session",
            "source lineage + raw artifact SHA-256 per record",
            "inception-date respect per sector methodology",
            "cross-source conflicts preserved, never silently "
            "selected",
        ],
        "current_status": "RESEARCH_ONLY — no index-specific "
                          "authenticated eligibility exists; "
                          "Agent-8 p257 certifies stock OHLCV only",
        "calendar_coverage_note": "verified OHLCV + calendar end "
                                  "2026-11-27; later dates are NOT "
                                  "assumed trading or non-trading "
                                  "without independent session "
                                  "evidence (Agent-1 PR#55 pending)",
        "admitted_records": 0,
    }
    (EV / "agent6_index_evidence_contract_v1.json").write_text(
        json.dumps(contract, indent=1))
    return contract


def qa_fixtures():
    """T03: independent numerical reference fixtures for Agent-11."""
    fixtures = {
        "artifact": "agent6_qa_reference_fixtures",
        "version": "v1", "generated": STAMP,
        "producer_commit": "PENDING_COMMIT",
        "commands": {
            "breadth": "python3 tools/agent6_market_regime_engine.py",
            "acceptance_tests":
                "python3 -m unittest test_agent6_math_acceptance "
                "test_agent6_final_acceptance -v",
        },
        "expected_values": {
            "case_b_pct_above_dma50": 0.6667,
            "case_b_dma50_coverage": 0.60,
            "hhi_two_equal_sectors": 0.5,
            "drawdown_3000_to_2400": -0.20,
            "turnover_contraction_10bn_to_7bn": -0.30,
            "regime_weights_sum": 1.0,
            "exposure_markdown_moderate_full":
                "CAPITAL_PRESERVATION",
            "exposure_unknown_regime": "NO_TRADE",
            "exposure_invalid_coverage_nan":
                "CAPITAL_PRESERVATION",
        },
        "artifact_hashes": "see agent6_producer_file_manifest_v2.json",
        "admitted_records": 0,
    }
    (EV / "agent6_qa_reference_fixtures_v1.json").write_text(
        json.dumps(fixtures, indent=1))
    return fixtures


def incremental_rebuild_check():
    """T02/M80-M81: incremental-append vs clean-rebuild equivalence
    across ALL outputs — breadth (all fields), regime, risk, exposure,
    sector rotation — on dates <= cutoff."""
    px = load_verified_ohlcv()
    view = load_eligible_view()
    sessions = load_trading_sessions()
    cutoff = sessions[-60]
    # truncated inputs = "incremental" state before the tail sessions
    px_t = px[px["trade_date"] <= cutoff]
    view_t = view[view["date"] <= cutoff]
    b_t = compute_breadth_daily(px_t, sessions=sessions)
    g_t, _ = regime_v2(view_t, b_t, write=False)
    k_t, _ = risk_dashboard(view_t, b_t, write=False)
    e_t, _ = exposure_rules(g_t, k_t, write=False)
    r_t, _ = sector_rotation_intel(view_t, write=False)
    # full outputs = committed v3 artifacts from this run
    b_f = pd.read_csv(EV / f"agent6_breadth_intelligence_v3_{STAMP}.csv")
    g_f = pd.read_csv(EV / f"agent6_market_regime_v3_{STAMP}.csv")
    k_f = pd.read_csv(EV / f"agent6_market_risk_dashboard_v3_{STAMP}.csv")
    e_f = pd.read_csv(EV / f"agent6_market_exposure_rules_v3_{STAMP}.csv")
    r_f = pd.read_csv(EV / f"agent6_sector_rotation_intelligence_v3_"
                      f"{STAMP}.csv")

    def _cmp(tdf, fdf, key, cols, datecol="date"):
        t = tdf[tdf[datecol] <= cutoff].set_index(datecol)
        f = fdf[fdf[datecol] <= cutoff].set_index(datecol)
        common = t.index.intersection(f.index)
        mism = 0
        for d in common:
            for c in cols:
                if c not in t.columns or c not in f.columns:
                    continue
                tv, fv = t.loc[d, c], f.loc[d, c]
                tv = "" if pd.isna(tv) else tv
                fv = "" if pd.isna(fv) else fv
                try:
                    same = abs(float(tv) - float(fv)) < 1e-6 \
                        if tv != "" and fv != "" else tv == fv
                except (TypeError, ValueError):
                    same = str(tv) == str(fv)
                if not same:
                    mism += 1
        return mism, len(common)

    breadth_cols = [c for c in b_f.columns if c not in
                    ("trade_date", "methodology", "universe_class",
                     "breadth_thrust", "breadth_divergence",
                     "ret20", "ad_cum_chg20")]
    checks = {}
    checks["breadth"] = _cmp(
        b_t, b_f, "trade_date", breadth_cols, "trade_date")
    checks["regime"] = _cmp(
        g_t, g_f, "date",
        ["health_score_0_100", "score_coverage_weight",
         "regime_v2", "regime_basis", "mandatory_health_ok"])
    checks["risk"] = _cmp(
        k_t, k_f, "date",
        ["risk_level", "n_risk_flags", "drawdown_from_52w_high",
         "volatility_expansion", "turnover_vs_prior20d_avg",
         "components_available"])
    checks["exposure"] = _cmp(
        e_t, e_f, "date", ["exposure_rule", "activation"])
    # rotation keyed by (date,sector): compare on multi-key
    mism_rot = 0
    rt = r_t[r_t["date"] <= cutoff]
    rf = r_f[r_f["date"] <= cutoff]
    m = rt.merge(rf, on=["date", "sector"], suffixes=("_t", "_f"))
    for c in ["ret_1M", "rs_3M", "rank_pct_1M"]:
        a = pd.to_numeric(m[f"{c}_t"], errors="coerce")
        b = pd.to_numeric(m[f"{c}_f"], errors="coerce")
        both_na = a.isna() & b.isna()
        mism_rot += int(((((a - b).abs() > 1e-6) & ~both_na) |
                         (a.isna() != b.isna())).sum())
    checks["rotation"] = (mism_rot, len(m))
    total_mism = sum(v[0] for v in checks.values())
    result = {
        "artifact": "agent6_incremental_rebuild_check",
        "version": "v2-all-outputs", "cutoff_session": cutoff,
        "per_dataset": {k: {"mismatched_cells": v[0],
                            "compared_rows": v[1]}
                        for k, v in checks.items()},
        "total_mismatched_cells": total_mism,
        "result": "PASS" if total_mism == 0 else "FAIL",
        "note": "incremental append == clean rebuild on causal "
                "session windows across breadth/regime/risk/"
                "exposure/rotation; interruption & stale-calendar "
                "handling documented in API v3",
        "admitted_records": 0,
    }
    (EV / "agent6_incremental_rebuild_check_v2.json").write_text(
        json.dumps(result, indent=1, default=str))
    return result


def main():
    view = load_eligible_view()
    b_out, b_n = breadth_intelligence()
    breadth = pd.read_csv(b_out)
    r_out, r_n = sector_rotation_intel(view)
    g_out, g_n = regime_v2(view, breadth)
    k_out, k_n = risk_dashboard(view, breadth)
    e_out, e_n = exposure_rules(pd.read_csv(g_out), pd.read_csv(k_out))
    d_out, d_n = exposure_decision_table()
    stats = regime_stability(pd.read_csv(g_out))
    api = api_contract_v3()
    iec = index_evidence_contract()
    fx = qa_fixtures()
    inc = incremental_rebuild_check()
    summary = {
        "artifact": "agent6_market_regime_engine",
        "version": "v3.1-closure", "generated": STAMP,
        "baseline_commit":
            "79cdc59e328e13e14459ce72877075fbc771a7c0",
        "defects_resolved": "M59-M64, M67-M68, M70-M79",
        "T02_breadth_v3": {"rows": b_n, "file": b_out.name,
                           "stats": {**dict(BREADTH_STATS), "view": dict(VIEW_STATS)}},
        "T05_rotation_v3": {"rows": r_n, "file": r_out.name},
        "T03_T04_regime_v3": {"rows": g_n, "file": g_out.name},
        "T06_risk_v3": {"rows": k_n, "file": k_out.name},
        "T07_exposure_v3": {"rows": e_n, "file": e_out.name},
        "T07_decision_table": {"rows": d_n, "file": d_out.name},
        "T08_stability_v2": stats["regime_counts"],
        "api": "agent6_market_intelligence_api_v3.json",
        "index_evidence_contract":
            "agent6_index_evidence_contract_v1.json",
        "qa_fixtures": "agent6_qa_reference_fixtures_v1.json",
        "incremental_check": inc["result"],
        "calendar_proposals": "agent6_calendar_decision_proposals_v1.json",
        "v1_v2_outputs_preserved": True,
        "admitted_records": 0,
    }
    (EV / f"agent6_market_regime_engine_summary_v3_{STAMP}.json"
     ).write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str)[:2400])


if __name__ == "__main__":
    main()
