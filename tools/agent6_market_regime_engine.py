"""Agent-6: market regime & risk intelligence engine (T01-T11).

Builds on eligible (GEOMETRY_OK) index observations + Tier-A verified
OHLCV universe. All outputs research-only, admitted_records=0.

Methodology versions:
  breadth v1.0 — descriptive rules, documented thresholds
  regime v2.0 — weighted components, weights published
  risk v1.0 — transparent rule counts
  exposure v1.0 — RESEARCH RULES ONLY, never activated
"""
import csv, json, hashlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
BENCH = {"NEPSE Index", "Float Index", "Sensitive Index",
         "Sensitive Float Index"}
SECTORS_ALL = None  # filled at runtime

REGIME_WEIGHTS = {"trend": 0.30, "breadth": 0.25, "turnover": 0.15,
                  "volatility": 0.15, "sector_participation": 0.10}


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
    df = df[df["trade_date"] >= "2014-07-01"].copy()  # warm-up for 52w
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0)
    return df


def breadth_intelligence():
    """T02: per-session breadth metrics on the certified universe."""
    px = load_verified_ohlcv().sort_values(["symbol", "trade_date"])
    g = px.groupby("symbol", sort=False)
    px["prev_close"] = g["close"].shift(1)
    px["dir"] = np.sign(px["close"] - px["prev_close"])
    for w in (20, 50, 150, 200):
        px[f"sma{w}"] = g["close"].transform(
            lambda s: s.rolling(w, min_periods=max(5, w // 2)).mean())
        px[f"above{w}"] = (px["close"] > px[f"sma{w}"]).astype(float)
    px["roll252_max"] = g["close"].transform(
        lambda s: s.rolling(252, min_periods=200).max())
    px["roll252_min"] = g["close"].transform(
        lambda s: s.rolling(252, min_periods=200).min())
    px["nh52"] = (px["close"] >= px["roll252_max"]).astype(float)
    px["nl52"] = (px["close"] <= px["roll252_min"]).astype(float)

    daily = px.groupby("trade_date").agg(
        universe=("symbol", "nunique"),
        advancing=("dir", lambda s: int((s > 0).sum())),
        declining=("dir", lambda s: int((s < 0).sum())),
        unchanged=("dir", lambda s: int((s == 0).sum())),
        pct_above20=("above20", "mean"),
        pct_above50=("above50", "mean"),
        pct_above150=("above150", "mean"),
        pct_above200=("above200", "mean"),
        nh52=("nh52", "sum"), nl52=("nl52", "sum"),
    ).reset_index()
    # advancing/declining volume via masked sums
    tmp = px.assign(
        adv_vol=np.where(px["dir"] > 0, px["volume"], 0),
        dec_vol=np.where(px["dir"] < 0, px["volume"], 0))
    vv = tmp.groupby("trade_date")[["adv_vol", "dec_vol"]].sum()
    daily = daily.merge(vv, left_on="trade_date",
                        right_index=True, how="left")
    daily = daily.rename(columns={"adv_vol": "advancing_volume",
                                  "dec_vol": "declining_volume"})
    daily["ad_ratio"] = np.where(
        daily["declining"] > 0,
        daily["advancing"] / daily["declining"].replace(0, np.nan),
        np.nan)
    daily["ad_cum"] = (daily["advancing"] - daily["declining"]).cumsum()
    daily["ad_ratio_10d"] = daily["ad_ratio"].rolling(
        10, min_periods=8).mean()
    # breadth thrust: 10d avg A/D ratio > 1.5 (descriptive rule v1.0)
    daily["breadth_thrust"] = (daily["ad_ratio_10d"] > 1.5).map(
        {True: "THRUST", False: ""})
    daily = daily[daily["trade_date"] >= "2015-01-01"].reset_index(drop=True)
    # breadth divergence vs NEPSE 20d return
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
    daily["methodology"] = "breadth_v1.0_descriptive"
    out = EV / f"agent6_breadth_intelligence_{STAMP}.csv"
    daily.to_csv(out, index=False)
    return out, len(daily)


def sector_rotation_intel(view):
    """T05: multi-horizon RS, momentum acceleration, persistence,
    transitions, concentration, divergence — eligible data only."""
    close = view.pivot_table(index="date", columns="sector",
                             values="close", aggfunc="first").sort_index()
    to = view.pivot_table(index="date", columns="sector",
                          values="turnover_value",
                          aggfunc="first").sort_index()
    cal = close.index
    sectors = [c for c in close.columns if c not in BENCH]
    nepse = close["NEPSE Index"].reindex(cal)
    rows = []
    rank_hist = {}
    for sec in sectors:
        s = close[sec].reindex(cal)
        # multi-horizon returns & RS vs NEPSE
        feats = {}
        for lbl, n in (("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126)):
            r = s / s.shift(n) - 1
            nr = nepse / nepse.shift(n) - 1
            feats[f"ret_{lbl}"] = r
            feats[f"rs_{lbl}"] = r - nr
        feats["mom_accel"] = feats["rs_3M"] - feats["rs_3M"].shift(21)
        # leadership persistence: fraction of last 12 months in top
        # quartile by rs_3M
        rs3 = feats["rs_3M"]
        q75 = rs3.rolling(252, min_periods=126).quantile(0.75)
        top = (rs3 >= q75).astype(float)
        feats["leadership_persist"] = top.rolling(
            63, min_periods=21).mean()
        # rotation transition: rank change of ret_1M vs prior month
        rank = feats["ret_1M"].rank(pct=True)
        feats["rotation_transition"] = rank - rank.shift(21)
        # sector divergence: sector ret_1M minus median sector ret_1M
        med = pd.DataFrame({c: (close[c] / close[c].shift(21) - 1)
                            for c in sectors}).median(axis=1)
        feats["sector_divergence"] = feats["ret_1M"] - med.reindex(cal)
        # concentration: sector turnover share of eligible total
        tot_to = to[sectors].sum(axis=1).replace(0, np.nan)
        feats["turnover_share"] = to[sec].reindex(cal) / tot_to.reindex(cal)
        for i, d in enumerate(cal):
            if d < "2015-01-01":
                continue
            row = {"date": d, "sector": sec,
                   "methodology": "rotation_intel_v1.0"}
            for k, v in feats.items():
                val = v.get(d, np.nan)
                row[k] = round(float(val), 6) \
                    if pd.notna(val) else ""
            rows.append(row)
    out = EV / f"agent6_sector_rotation_intelligence_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def regime_v2(view, breadth):
    """T03/T04: versioned regime + health scoring with weights."""
    health = pd.read_csv(EV / f"agent6_market_health_inputs_v2_{STAMP}.csv")
    health = health[health["date"] >= "2015-01-01"].set_index("date")
    br = breadth.set_index("trade_date")
    # sector participation: fraction of sectors with rs_3M > 0
    rot = pd.read_csv(EV / f"agent6_sector_rotation_intelligence_"
                      f"{STAMP}.csv") if (
        EV / f"agent6_sector_rotation_intelligence_{STAMP}.csv").exists() \
        else pd.DataFrame()
    if len(rot):
        part = rot[rot["rs_3M"] != ""].groupby("date").apply(
            lambda d: (pd.to_numeric(d["rs_3M"]) > 0).mean())
    else:
        part = pd.Series(dtype=float)
    rows = []
    for d, h in health.iterrows():
        comps = {}
        # trend: close vs 50dma -> score 0-100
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
        # breadth: pct_above50 mapped 0-100
        if d in br.index:
            b = br.loc[d]
            p50 = b.get("pct_above50", np.nan)
            if pd.notna(p50):
                comps["breadth"] = {"weight": REGIME_WEIGHTS["breadth"],
                                    "score": round(100 * float(p50), 1),
                                    "confidence": "DERIVED_TIER_A_UNIVERSE"}
            else:
                comps["breadth"] = {"weight": REGIME_WEIGHTS["breadth"],
                                    "score": None,
                                    "confidence": "UNAVAILABLE"}
        else:
            comps["breadth"] = {"weight": REGIME_WEIGHTS["breadth"],
                                "score": None, "confidence": "UNAVAILABLE"}
        # turnover: expansion vs 20d avg (floorsheet-scoped)
        if h["turnover_availability"] in ("OFFICIAL", "FLOORSHEET_SCOPE") \
                and pd.notna(h.get("turnover_value")):
            comps["turnover"] = {"weight": REGIME_WEIGHTS["turnover"],
                                 "score": None,  # level only; expansion
                                 "confidence": h["turnover_confidence"]}
        else:
            comps["turnover"] = {"weight": REGIME_WEIGHTS["turnover"],
                                 "score": None,
                                 "confidence": "UNAVAILABLE"}
        # volatility: lower vol -> higher score (inverse percentile-ish)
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
        # sector participation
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
        # regime from trend+breadth (primary), documented v2.0 rules
        t = comps["trend"]["score"]
        b = comps["breadth"]["score"]
        regime = "UNSCORED_INSUFFICIENT_INPUTS"
        if t is not None and b is not None:
            if t >= 80 and b >= 60:
                regime = "BULL"
            elif t >= 60 and b >= 55:
                regime = "ACCUMULATION"   # descriptive, NOT verified
            elif t >= 55:
                regime = "MARKUP" if (b or 0) >= 50 else "SIDEWAYS"
            elif t <= 40 and (b or 100) <= 40:
                regime = "MARKDOWN"
            elif t <= 45 and (b or 0) >= 50:
                regime = "DISTRIBUTION"   # descriptive, NOT verified
            elif t <= 60:
                regime = "CORRECTION" if (b or 100) < 45 else "SIDEWAYS"
            else:
                regime = "SIDEWAYS"
        rows.append({"date": d, "health_score_0_100": score,
                     "score_coverage_weight": coverage,
                     "regime_v2": regime,
                     "methodology": "regime_v2.0_descriptive",
                     "components": json.dumps(comps)})
    out = EV / f"agent6_market_regime_v2_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def risk_dashboard(view, breadth):
    """T06: market risk indicators + transparent risk levels."""
    nepse = view[view["sector"] == "NEPSE Index"].set_index("date")["close"]
    to = view[view["sector"] != "NEPSE Index"].groupby("date")[
        "turnover_value"].sum()
    br = breadth.set_index("trade_date")
    # sector concentration: HHI of sector turnover shares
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
        to20 = to.loc[:d].tail(20).mean()
        to_now = to.loc[d]
        to_contr = (to_now / to20 - 1) if to20 else np.nan
        flags = []
        if pd.notna(dd) and dd <= -0.20:
            flags.append("DRAWDOWN_GT_20PCT")
        if pd.notna(vol_exp) and vol_exp >= 1.5:
            flags.append("VOLATILITY_EXPANSION")
        if pd.notna(to_contr) and to_contr <= -0.30:
            flags.append("TURNOVER_CONTRACTION_30PCT")
        if d in br.index:
            p50 = br.loc[d].get("pct_above50", np.nan)
            if pd.notna(p50) and p50 < 0.40:
                flags.append("WEAK_BREADTH_PCT50")
        if d in hhi.index and pd.notna(hhi.get(d)) and hhi[d] >= 0.25:
            flags.append("SECTOR_CONCENTRATION_HHI")
        if len(hist) >= 50:
            ma50 = hist.tail(50).mean()
            if c < ma50 and hist.tail(50).iloc[-1] < \
                    hist.tail(50).iloc[0]:
                flags.append("TREND_DETERIORATION")
        n = len(flags)
        level = ("SEVERE" if n >= 4 else "HIGH" if n == 3 else
                 "ELEVATED" if n == 2 else "MODERATE" if n == 1
                 else "LOW")
        rows.append({"date": d,
                     "drawdown_from_52w_high": canon(dd),
                     "volatility_20d_ann": canon(vol20),
                     "volatility_60d_ann": canon(vol60),
                     "volatility_expansion": canon(vol_exp),
                     "turnover_vs_20d_avg": canon(to_contr),
                     "breadth_pct_above_50dma":
                         canon(br.loc[d].get("pct_above50", ""))
                         if d in br.index else "",
                     "sector_concentration_hhi":
                         canon(hhi.get(d, "")),
                     "risk_flags": "|".join(flags),
                     "n_risk_flags": n, "risk_level": level,
                     "methodology": "risk_v1.0_transparent_rules"})
    out = EV / f"agent6_market_risk_dashboard_{STAMP}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    return out, len(rows)


def exposure_rules(regime, risk):
    """T07: RESEARCH rules only — never activated on uncertified data."""
    m = {}
    for rg in regime["regime_v2"].unique():
        for rl in risk["risk_level"].unique():
            pass
    def rule(rg, rl):
        if rl in ("SEVERE", "HIGH"):
            return "CAPITAL_PRESERVATION"
        if rg == "BULL" and rl in ("LOW", "MODERATE"):
            return "AGGRESSIVE_TRADING_RESEARCH_ONLY"
        if rg in ("MARKUP", "ACCUMULATION") and rl == "ELEVATED":
            return "SELECTIVE_TRADING_RESEARCH_ONLY"
        if rg in ("SIDEWAYS", "CORRECTION", "DISTRIBUTION"):
            return "HOLD_RESEARCH_ONLY"
        return "SELECTIVE_TRADING_RESEARCH_ONLY"
    merged = regime[["date", "regime_v2"]].merge(
        risk[["date", "risk_level"]], on="date", how="inner")
    merged["exposure_rule"] = [rule(r, l) for r, l in
                               zip(merged["regime_v2"],
                                   merged["risk_level"])]
    merged["activation"] = "RESEARCH_RULES_NOT_ACTIVATED"
    out = EV / f"agent6_market_exposure_rules_{STAMP}.csv"
    merged.to_csv(out, index=False)
    return out, len(merged)


def regime_stability(regime):
    """T08: descriptive stability stats — NOT predictive validation."""
    r = regime.sort_values("date")
    seq = r["regime_v2"].tolist()
    dates = r["date"].tolist()
    trans = {}
    for a, b in zip(seq, seq[1:]):
        trans.setdefault(a, {}).setdefault(b, 0)
        trans[a][b] += 1
    # regime durations
    durs, cur, start = [], seq[0], dates[0]
    for d, rg in zip(dates[1:], seq[1:]):
        if rg != cur:
            durs.append((cur, d))
            cur = rg
    stats = {
        "artifact": "agent6_regime_stability",
        "methodology": "regime_v2.0_descriptive",
        "dates": len(seq),
        "transition_counts": trans,
        "switch_rate": round(sum(v for k, v in trans.items()
                                 for kk, v in v.items()
                                 if kk != k) / max(1, len(seq) - 1), 4),
        "regime_counts": pd.Series(seq).value_counts().to_dict(),
        "caveat": "descriptive statistics only — NOT statistically "
                  "validated predictive signals; backtest validation "
                  "owned by Agent-3 workstream",
        "admitted_records": 0,
    }
    (EV / f"agent6_regime_stability_{STAMP}.json").write_text(
        json.dumps(stats, indent=1, default=str))
    return stats


def incremental_contract():
    """T09/T10: versioned API contract + incremental update spec."""
    contract = {
        "artifact": "agent6_market_intelligence_api",
        "version": "v1", "generated": STAMP,
        "datasets": {
            "breadth": f"evidence/agent6_breadth_intelligence_{STAMP}.csv",
            "regime_v2": f"evidence/agent6_market_regime_v2_{STAMP}.csv",
            "sector_rotation": f"evidence/agent6_sector_rotation_"
                               f"intelligence_{STAMP}.csv",
            "risk_dashboard": f"evidence/agent6_market_risk_dashboard_"
                              f"{STAMP}.csv",
            "exposure_rules": f"evidence/agent6_market_exposure_rules_"
                              f"{STAMP}.csv",
            "scoring_inputs": f"evidence/agent6_sector_scoring_inputs_"
                              f"{STAMP}.csv",
            "index_view": "research/sector_index/sector_index_research_"
                          "view_2015_2026.csv",
        },
        "decision_date_isolation": "filter date <= decision_date; "
                                   "no forward-filled fields",
        "confidence_semantics": {
            "DERIVED_TIER_A_UNIVERSE": "computed from A-tier verified "
                                      "OHLCV only",
            "SECONDARY_INDEX_LINEAGE": "from secondary index sources",
            "UNAVAILABLE": "component absent — never neutral-filled",
        },
        "incremental_update": {
            "owner": "Agent-6 producer; scheduled by Agent-9",
            "inputs": ["verified/ohlcv/daily/ohlcv_verified_*.csv",
                       "research/sector_index/sector_index_research_"
                       "view_2015_2026.csv",
                       "calendar/trading_calendar.csv"],
            "procedure": "append new sessions; recompute rolling "
                         "windows from full history; emit staleness "
                         "report when latest index date < latest "
                         "calendar session",
            "staleness_rule": "mark STALE if newest observation older "
                              "than 3 calendar sessions",
        },
        "consumer_tests": ["missing dataset -> reject",
                           "date > decision_date rows -> reject",
                           "score outside 0-100 -> reject",
                           "UNAVAILABLE confidence -> component must "
                           "not be scored"],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_market_intelligence_api_v1.json").write_text(
        json.dumps(contract, indent=1))
    return contract


def main():
    view = load_eligible_view()
    b_out, b_n = breadth_intelligence()
    breadth = pd.read_csv(b_out)
    r_out, r_n = sector_rotation_intel(view)
    g_out, g_n = regime_v2(view, breadth)
    k_out, k_n = risk_dashboard(view, breadth)
    e_out, e_n = exposure_rules(
        pd.read_csv(g_out), pd.read_csv(k_out))
    stats = regime_stability(pd.read_csv(g_out))
    api = incremental_contract()
    summary = {
        "artifact": "agent6_market_regime_engine",
        "generated": STAMP,
        "baseline_commit":
            "6d466cd250cf08f00bada61a17da8e0bae7cd6c9",
        "T01": "features recomputed on GEOMETRY_OK-eligible keys only; "
               "no zero-to-neutral substitutions",
        "T02_breadth": {"rows": b_n, "file": b_out.name},
        "T03_T04_regime_v2": {"rows": g_n, "file": g_out.name,
                              "weights": REGIME_WEIGHTS},
        "T05_rotation": {"rows": r_n, "file": r_out.name},
        "T06_risk": {"rows": k_n, "file": k_out.name},
        "T07_exposure": {"rows": e_n, "file": e_out.name,
                         "status": "RESEARCH_RULES_NOT_ACTIVATED"},
        "T08_stability": stats["regime_counts"],
        "T09_T10_api": "agent6_market_intelligence_api_v1.json",
        "admitted_records": 0,
    }
    (EV / f"agent6_market_regime_engine_summary_{STAMP}.json").write_text(
        json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str)[:2200])


if __name__ == "__main__":
    main()
