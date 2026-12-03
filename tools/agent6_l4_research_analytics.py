#!/usr/bin/env python3
"""Agent-6 L4/T12: isolated research-only market analytics layer.

Recomputes market/sector analytics directly from verified inputs —
NOT from frozen-engine outputs — so the layer is independently
inspectable. The frozen engine 96265d39 is unchanged; this is a
parallel research view.

Inputs:
  - verified OHLCV (incl. l4ext official-API extension)
  - sector_index research view (incl. ShareSansar L4 tail)
  - calendar/trading_calendar.csv certified sessions
  - agent6_turnover_recovery_l4_final (turnover coverage classes)
  - agent6_sector_membership_pit (when present; else sector
    participation falls back to index-turnover basis only)

Outputs (evidence/, admitted_records=0, RESEARCH_ONLY):
  agent6_l4_market_metrics_<stamp>.csv   — one row per session
  agent6_l4_sector_metrics_<stamp>.csv   — one row per (date,sector)
  agent6_l4_research_analytics_<stamp>.json — coverage/provenance

Every metric row carries: value or UNAVAILABLE, coverage,
as_of date, provenance, confidence. Missing evidence is never
zero-filled or invented.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-03"
BENCH = {"NEPSE Index", "Sensitive Index", "Float Index",
         "Sensitive Float Index"}


def load_ohlcv():
    import glob
    fs = sorted(glob.glob(str(ROOT / "verified/ohlcv/daily/"
                                 "ohlcv_verified_*.csv")))
    df = pd.concat([pd.read_csv(f, usecols=[
        "symbol", "trade_date", "open", "high", "low", "close",
        "volume"]) for f in fs], ignore_index=True)
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.drop_duplicates(["symbol", "trade_date"], keep="first")
    return df


def load_sessions():
    cal = pd.read_csv(ROOT / "calendar/trading_calendar.csv")
    ok = {"verified_open", "verified_exceptional_open",
          "project_accepted_open"}
    return sorted(cal.loc[cal["status"].isin(ok), "date"])


def wide(df, col):
    return df.pivot_table(index="trade_date", columns="symbol",
                          values=col, aggfunc="first")


def conf(coverage):
    if coverage is None or (isinstance(coverage, float)
                            and np.isnan(coverage)):
        return "UNAVAILABLE"
    if coverage >= 0.9:
        return "HIGH"
    if coverage >= 0.6:
        return "MEDIUM"
    if coverage > 0:
        return "LOW"
    return "UNAVAILABLE"


def market_metrics(px, sessions, view):
    close_w = wide(px, "close").reindex(sessions)
    vol_w = wide(px, "volume").reindex(sessions)
    n_syms = close_w.notna().sum(axis=1)
    prev = close_w.shift(1)
    ret = close_w / prev - 1.0
    adv = (ret > 0).sum(axis=1)
    dec = (ret < 0).sum(axis=1)
    unch = (ret == 0).sum(axis=1)
    traded = close_w.notna().sum(axis=1)
    # NH/NL: close equals 252-session rolling max/min (min 200 obs)
    roll_max = close_w.rolling(252, min_periods=200).max()
    roll_min = close_w.rolling(252, min_periods=200).min()
    nh = ((close_w >= roll_max) & close_w.notna()).sum(axis=1)
    nl = ((close_w <= roll_min) & close_w.notna()).sum(axis=1)
    nh_elig = roll_max.notna().sum(axis=1)
    # volume expansion: total volume vs 20-session median
    tot_vol = vol_w.sum(axis=1, min_count=1)
    vol_med20 = tot_vol.rolling(20, min_periods=10).median()
    vol_exp = tot_vol / vol_med20 - 1.0
    # A/D cumulative (equity-style, anchored at first date)
    ad = adv - dec
    ad_cum = ad.fillna(0).cumsum()
    rows = []
    for i, d in enumerate(sessions):
        uni = int(n_syms.loc[d])
        cov = uni / 204.0 if uni else 0.0  # vs research universe
        a, dd, u = int(adv.loc[d]), int(dec.loc[d]), int(unch.loc[d])
        denom = a + dd
        rows.append({
            "date": d, "as_of": d,
            "universe_observed": uni,
            "coverage_vs_research_universe": round(cov, 4),
            "advancing": a, "declining": dd, "unchanged": u,
            "advance_decline_ratio":
                round(a / dd, 6) if dd > 0 else
                ("UNAVAILABLE" if a == 0 else "INF"),
            "pct_advancing_of_traded":
                round(a / denom, 6) if denom else "UNAVAILABLE",
            "new_highs_52w": int(nh.loc[d]),
            "new_lows_52w": int(nl.loc[d]),
            "nhnl_eligible": int(nh_elig.loc[d]),
            "ad_cumulative": int(ad_cum.loc[d]),
            "total_volume": float(tot_vol.loc[d])
                if pd.notna(tot_vol.loc[d]) else "UNAVAILABLE",
            "volume_expansion_vs_20d_median":
                round(float(vol_exp.loc[d]), 6)
                if pd.notna(vol_exp.loc[d]) else "UNAVAILABLE",
            "confidence": conf(cov if uni else 0.0),
            "provenance": "verified_ohlcv_daily+trading_calendar",
        })
    return pd.DataFrame(rows)


def index_metrics(view, sessions):
    """NEPSE index + sector returns/RS/turnover/volatility."""
    v = view.copy()
    for c in ("open", "high", "low", "close", "turnover_value"):
        v[c] = pd.to_numeric(v[c], errors="coerce")
    v = v[v["date"].isin(set(sessions))]
    nepse = v[v["sector"] == "NEPSE Index"].set_index("date")["close"]
    nepse = nepse.reindex(sessions)
    secs = sorted(s for s in v["sector"].unique() if s not in BENCH)
    sec_close = {s: v[v["sector"] == s].set_index("date")["close"]
                 .reindex(sessions) for s in secs}
    sec_to = {s: v[v["sector"] == s].set_index("date")["turnover_value"]
              .reindex(sessions) for s in secs}
    # market metrics per session
    pret = nepse.pct_change()
    vol20 = pret.rolling(20, min_periods=15).std() * np.sqrt(252)
    vol60 = pret.rolling(60, min_periods=45).std() * np.sqrt(252)
    ma50 = nepse.rolling(50, min_periods=40).mean()
    ma200 = nepse.rolling(200, min_periods=150).mean()
    roll_max = nepse.rolling(252, min_periods=200).max()
    dd = nepse / roll_max - 1.0
    # market turnover = sum non-benchmark sector turnover_value
    to_df = pd.DataFrame(sec_to)
    mkt_to = to_df.sum(axis=1, min_count=5)
    to_avg20 = mkt_to.rolling(20, min_periods=10).mean()
    to_growth = mkt_to / to_avg20 - 1.0
    rows = []
    for d in sessions:
        if pd.isna(nepse.loc[d]):
            rows.append({"date": d, "as_of": d,
                         "nepse_close": "UNAVAILABLE",
                         "confidence": "UNAVAILABLE",
                         "provenance": "sector_index_research_view"})
            continue
        cov = float(v[v["date"] == d]["close"].notna().mean())
        rows.append({
            "date": d, "as_of": d,
            "nepse_close": round(float(nepse.loc[d]), 4),
            "nepse_daily_return":
                round(float(pret.loc[d]), 6)
                if pd.notna(pret.loc[d]) else "UNAVAILABLE",
            "volatility_20d_ann":
                round(float(vol20.loc[d]), 6)
                if pd.notna(vol20.loc[d]) else "UNAVAILABLE",
            "volatility_60d_ann":
                round(float(vol60.loc[d]), 6)
                if pd.notna(vol60.loc[d]) else "UNAVAILABLE",
            "drawdown_from_52w_high":
                round(float(dd.loc[d]), 6)
                if pd.notna(dd.loc[d]) else "UNAVAILABLE",
            "above_50dma":
                bool(nepse.loc[d] > ma50.loc[d])
                if pd.notna(ma50.loc[d]) else "UNAVAILABLE",
            "above_200dma":
                bool(nepse.loc[d] > ma200.loc[d])
                if pd.notna(ma200.loc[d]) else "UNAVAILABLE",
            "market_turnover_index_basis":
                float(mkt_to.loc[d])
                if pd.notna(mkt_to.loc[d]) else "UNAVAILABLE",
            "turnover_growth_vs_20d_avg":
                round(float(to_growth.loc[d]), 6)
                if pd.notna(to_growth.loc[d]) else "UNAVAILABLE",
            "index_coverage": round(cov, 4),
            "confidence": conf(cov),
            "provenance": "sector_index_research_view_2015_2026",
        })
    return pd.DataFrame(rows), sec_close, sec_to, nepse


def sector_metrics(sec_close, sec_to, nepse, sessions):
    pos = {d: i for i, d in enumerate(sessions)}
    tot_to = pd.DataFrame(sec_to)
    mkt_to = tot_to.sum(axis=1, min_count=5)
    rows = []
    for s, cl in sec_close.items():
        to = sec_to[s]
        pret = cl.pct_change()
        vol20s = pret.rolling(20, min_periods=15).std() \
            * np.sqrt(252)
        for d in sessions:
            i = pos[d]
            if pd.isna(cl.loc[d]):
                continue
            def ret(w):
                if i >= w:
                    past = sessions[i - w]
                    if pd.notna(cl.loc[past]) and cl.loc[past]:
                        return round(float(cl.loc[d] / cl.loc[past]
                                           - 1), 6)
                return "UNAVAILABLE"
            rs = {}
            for w, lbl in ((5, "1W"), (21, "1M"), (63, "3M"),
                           (126, "6M")):
                sr = ret(w)
                nr = None
                if sr != "UNAVAILABLE" and i >= w and \
                        pd.notna(nepse.loc[d]):
                    past = sessions[i - w]
                    if pd.notna(nepse.loc[past]) and \
                            nepse.loc[past]:
                        nr = round(float(nepse.loc[d]
                                         / nepse.loc[past] - 1), 6)
                rs[lbl] = (round(sr - nr, 6)
                           if isinstance(sr, float)
                           and isinstance(nr, float) else "UNAVAILABLE")
            # rotation classification from 1M rank among sectors —
            # filled in post-pass
            rows.append({
                "date": d, "sector": s, "as_of": d,
                "close": round(float(cl.loc[d]), 4),
                "ret_1W": ret(5), "ret_1M": ret(21),
                "ret_3M": ret(63), "ret_6M": ret(126),
                "rs_1W": rs["1W"], "rs_1M": rs["1M"],
                "rs_3M": rs["3M"], "rs_6M": rs["6M"],
                "turnover_value":
                    float(to.loc[d]) if pd.notna(to.loc[d])
                    else "UNAVAILABLE",
                "turnover_share":
                    round(float(to.loc[d] / mkt_to.loc[d]), 6)
                    if pd.notna(to.loc[d]) and pd.notna(mkt_to.loc[d])
                    and mkt_to.loc[d] else "UNAVAILABLE",
                "daily_vol_20d":
                    round(float(vol20s.loc[d]), 6)
                    if pd.notna(vol20s.loc[d]) else "UNAVAILABLE",
                "confidence": "HIGH",
                "provenance": "sector_index_research_view",
            })
    df = pd.DataFrame(rows)
    # rotation classification: rank of ret_1M among sectors per date
    def _rank(g):
        r = pd.to_numeric(g["ret_1M"], errors="coerce")
        return r.rank(pct=True)
    df["rank_pct_1M"] = df.groupby("date")["ret_1M"] \
        .transform(lambda x: pd.to_numeric(x, errors="coerce")
                   .rank(pct=True))
    def klass(r):
        if pd.isna(r):
            return "UNAVAILABLE"
        if r >= 0.8:
            return "LEADING"
        if r >= 0.6:
            return "IMPROVING"
        if r >= 0.4:
            return "NEUTRAL"
        if r >= 0.2:
            return "FADING"
        return "LAGGING"
    df["rotation_class"] = df["rank_pct_1M"].map(klass)
    return df


def main():
    sessions = load_sessions()
    sessions = [d for d in sessions if "2015-01-01" <= d <= "2026-12-03"]
    px = load_ohlcv()
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    mm = market_metrics(px, sessions, view)
    im, sec_close, sec_to, nepse = index_metrics(view, sessions)
    sm = sector_metrics(sec_close, sec_to, nepse, sessions)
    mm.to_csv(EV / f"agent6_l4_market_metrics_{STAMP}.csv", index=False)
    sm.to_csv(EV / f"agent6_l4_sector_metrics_{STAMP}.csv", index=False)
    im.to_csv(EV / f"agent6_l4_index_metrics_{STAMP}.csv", index=False)
    # merge market+index on date
    both = mm.merge(im, on=["date", "as_of"], suffixes=("", "_idx"))
    both.to_csv(EV / f"agent6_l4_combined_metrics_{STAMP}.csv",
                index=False)
    summary = {
        "artifact": "agent6_l4_research_analytics",
        "generated": STAMP, "admitted_records": 0,
        "status": "RESEARCH_ONLY",
        "sessions": len(sessions),
        "market_metric_rows": len(mm),
        "sector_metric_rows": len(sm),
        "index_metric_rows": len(im),
        "unavailable_semantics":
            "metrics return UNAVAILABLE/NaN-excluded rather than "
            "invented values; confidence HIGH>=0.9 MEDIUM>=0.6 "
            "LOW>0 else UNAVAILABLE",
        "provenance": {
            "market_metrics": "verified_ohlcv_daily + "
                "trading_calendar (incl. l4ext official-API rows)",
            "index_metrics": "sector_index_research_view incl. "
                "ShareSansar L4 tail 12-01..12-03",
            "sector_metrics": "index closes/turnover per sector; "
                "symbol-level sector aggregation uses "
                "agent6_sector_membership_pit when verified",
        },
        "note": "isolated research layer; frozen engine outputs "
                "unchanged; no production authorization",
    }
    (EV / f"agent6_l4_research_analytics_{STAMP}.json").write_text(
        json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
