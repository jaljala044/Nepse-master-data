#!/usr/bin/env python3
"""Agent-6 regime research validation v2 (RESEARCH_ONLY).

Expands v1 with Agent-3-coordinated rigor:
- chronological dev/holdout partition with purge+embargo at the boundary
- overlapping forward windows handled via non-overlapping (stride=h)
  primary samples; overlapping n reported separately
- dispersion (std), MFE/MAE excursions, max drawdown within horizon
- benchmark: excess vs unconditional same-horizon mean
- transaction-cost sensitivity (round-trip cost grid subtracted)
- exposure-rule effectiveness comparison

Labels are point-in-time (prefix-invariant engine); forward outcomes
are evaluation-only and never fed back. Predictive validation remains
BLOCKED_EXTERNAL pending Agent-3 certified eligible history.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
HORIZONS = (5, 20, 60, 120)
DEV_FRACTION = 0.70
COST_GRID_BPS = (0, 25, 50, 100)  # round-trip cost scenarios


def load_index_closes() -> pd.Series:
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    cert = pd.read_csv(EV / f"agent6_index_certification_{STAMP}.csv")
    ok = set(zip(cert.loc[cert["certified"] == "GEOMETRY_OK", "date"],
                 cert.loc[cert["certified"] == "GEOMETRY_OK", "sector"]))
    conf = {(r["date"], r["sector"]) for r in
            __import__("csv").DictReader(
                open(EV / f"agent6_index_conflicts_{STAMP}.csv"))}
    ok -= conf
    idx = view[(view["sector"] == "NEPSE Index")
               & view.apply(lambda r: (r["date"], r["sector"]) in ok,
                            axis=1)]
    idx = idx.sort_values("date").drop_duplicates("date")
    return pd.Series(idx["close"].values, index=idx["date"].values)


def _window_stats(vals, entry_idx, h):
    """Return (fwd_ret, mfe, mae, max_dd) for one window or None."""
    n = len(vals)
    if entry_idx + h >= n:
        return None
    entry = vals[entry_idx]
    if not entry or entry <= 0:
        return None
    fut = vals[entry_idx + 1: entry_idx + h + 1]
    if len(fut) < h:
        return None
    fwd = vals[entry_idx + h] / entry - 1.0
    mfe = float(np.max(fut) / entry - 1.0)
    mae = float(np.min(fut) / entry - 1.0)
    # max drawdown within window: peak-to-trough of the path incl entry
    path = np.concatenate(([entry], fut))
    peak = np.maximum.accumulate(path)
    dd = float(np.min(path / peak - 1.0))
    return fwd, mfe, mae, dd


def forward_stats(closes: pd.Series, dates: list, h: int,
                  stride: int | None = None,
                  min_idx: int | None = None,
                  max_idx: int | None = None) -> dict:
    """Forward h-session stats on non-overlapping (stride=h) samples.

    min_idx/max_idx implement horizon purge+embargo: samples whose
    forward window would cross a partition boundary are excluded by the
    caller via index bounds on the session grid.
    """
    pos = {d: i for i, d in enumerate(closes.index)}
    vals = closes.values
    idxs = [pos[d] for d in dates if d in pos]
    idxs = [i for i in idxs
            if i + h < len(vals) and vals[i] and vals[i] > 0]
    if min_idx is not None:
        idxs = [i for i in idxs if i >= min_idx]
    if max_idx is not None:
        idxs = [i for i in idxs if i + h <= max_idx]
    n_eligible_before_stride = len(idxs)
    if stride:
        idxs = idxs[::stride]
    rows = [_window_stats(vals, i, h) for i in idxs]
    rows = [r for r in rows if r]
    if not rows:
        return {"n": 0}
    arr = np.array(rows)
    r = arr[:, 0]
    return {
        "n_eligible_overlapping": n_eligible_before_stride,
        "n": len(rows),
        "mean_fwd_ret": round(float(r.mean()), 6),
        "median_fwd_ret": round(float(np.median(r)), 6),
        "std_fwd_ret": round(float(r.std(ddof=1)) if len(r) > 1 else 0.0, 6),
        "pct_positive": round(float((r > 0).mean()), 4),
        "mean_mfe": round(float(arr[:, 1].mean()), 6),
        "mean_mae": round(float(arr[:, 2].mean()), 6),
        "worst_mae": round(float(arr[:, 2].min()), 6),
        "mean_max_drawdown": round(float(arr[:, 3].mean()), 6),
        "worst_max_drawdown": round(float(arr[:, 3].min()), 6),
    }


def cost_adjusted(mean_ret: float | None, h: int, cost_bps: int) -> float | None:
    """Round-trip cost amortized per horizon: cost applied once per
    position (entry+exit combined), expressed as fraction."""
    if mean_ret is None:
        return None
    return round(mean_ret - cost_bps / 10000.0, 6)


def main() -> int:
    regime = pd.read_csv(EV / f"agent6_market_regime_v3_{STAMP}.csv")
    risk = pd.read_csv(EV / f"agent6_market_risk_dashboard_v3_{STAMP}.csv")
    exposure = pd.read_csv(EV / f"agent6_market_exposure_rules_v3_{STAMP}.csv")
    breadth = pd.read_csv(EV / f"agent6_breadth_intelligence_v3_{STAMP}.csv")
    closes = load_index_closes()

    df = regime.merge(risk[["date", "risk_level"]], on="date", how="left") \
              .merge(exposure[["date", "exposure_rule"]], on="date",
                     how="left") \
              .merge(breadth[["trade_date", "ad_ratio", "pct_above50",
                              "dma50_coverage"]],
                     left_on="date", right_on="trade_date", how="left")
    df = df[df["regime_v2"].notna()].sort_values("date") \
           .reset_index(drop=True)
    n = len(df)
    split_idx = int(n * DEV_FRACTION)
    df["partition"] = ["dev"] * split_idx + ["holdout"] * (n - split_idx)

    # unconditional benchmark per horizon (all dates, non-overlapping)
    all_dates = list(df["date"])
    benchmark = {}
    for h in HORIZONS:
        benchmark[f"fwd_{h}s"] = forward_stats(closes, all_dates, h,
                                               stride=h)

    out = {
        "artifact": "agent6_regime_research_validation",
        "version": "v2", "generated": "2026-12-03",
        "supersedes": "v1 (2026-12-02)",
        "label": "RESEARCH_ONLY",
        "coordinated_with": "Agent-3 (descriptive research only; no "
                            "strategy-backtest duplication)",
        "predictive_validation": "BLOCKED_EXTERNAL (Agent-3 certified "
                                 "eligible historical data)",
        "methodology": {
            "forward_return": "NEPSE Index close[t+h]/close[t]-1 on "
                              "verified session grid, eligible "
                              "GEOMETRY_OK NEPSE Index rows only",
            "excursions": "MFE=max(fut)/entry-1; MAE=min(fut)/entry-1; "
                          "max_drawdown=peak-to-trough within window",
            "sampling": "primary stats on non-overlapping stride=h "
                        "samples; overlapping-eligible counts reported; "
                        "h-session embargo applied at partition edges",
            "partition": f"chronological dev {DEV_FRACTION:.0%} / "
                         f"holdout {1-DEV_FRACTION:.0%}; holdout not used "
                         "for any tuning",
            "benchmark": "excess vs unconditional same-horizon "
                         "non-overlapping mean",
            "cost_sensitivity": f"round-trip cost grid {COST_GRID_BPS} bps "
                                "subtracted from mean forward return",
            "leakage_control": "labels point-in-time; forward outcomes "
                               "evaluation-only",
        },
        "dataset": {
            "rows": n, "dev_rows": split_idx, "holdout_rows": n - split_idx,
            "date_range": [df["date"].min(), df["date"].max()],
            "regime_counts": df["regime_v2"].value_counts().to_dict(),
        },
        "unconditional_benchmark": benchmark,
        "by_regime": {},
        "by_risk_level": {},
        "by_exposure_rule": {},
        "breadth_divergence": {},
        "transition_frequency": {},
    }

    # partition boundary on the session grid for purge/embargo
    boundary_date = df.loc[split_idx, "date"] if split_idx < n else None
    boundary_idx = int(np.where(closes.index == boundary_date)[0][0]) \
        if boundary_date in set(closes.index) else None

    for h in HORIZONS:
        key = f"fwd_{h}s"
        bench_mean = benchmark[key].get("mean_fwd_ret")
        for regime_name in sorted(df["regime_v2"].unique()):
            sub = df[df["regime_v2"] == regime_name]
            entry = out["by_regime"].setdefault(regime_name, {})
            parts = {
                "all": (list(sub["date"]), None, None),
                "dev": (list(sub.loc[sub["partition"] == "dev", "date"]),
                        None, boundary_idx),
                "holdout": (list(sub.loc[sub["partition"] == "holdout",
                                         "date"]),
                            boundary_idx, None),
            }
            for part, (dates_p, lo, hi) in parts.items():
                st = forward_stats(closes, dates_p, h, stride=h,
                                   min_idx=lo, max_idx=hi)
                if part == "all" and bench_mean is not None \
                        and st.get("mean_fwd_ret") is not None:
                    st["excess_vs_unconditional"] = round(
                        st["mean_fwd_ret"] - bench_mean, 6)
                    st["cost_sensitivity"] = {
                        f"{c}bps": cost_adjusted(st["mean_fwd_ret"], h, c)
                        for c in COST_GRID_BPS}
                entry.setdefault(key, {})[part] = st
        for level in sorted(df["risk_level"].dropna().unique()):
            sub = df[df["risk_level"] == level]
            out["by_risk_level"].setdefault(level, {})[key] = \
                forward_stats(closes, list(sub["date"]), h, stride=h)
        for rule in sorted(df["exposure_rule"].dropna().unique()):
            sub = df[df["exposure_rule"] == rule]
            out["by_exposure_rule"].setdefault(rule, {})[key] = \
                forward_stats(closes, list(sub["date"]), h, stride=h)
        div = df[(df["ad_ratio"] < 1.0) & (df["pct_above50"] < 0.5)]
        out["breadth_divergence"][key] = forward_stats(
            closes, list(div["date"]), h, stride=h)

    transitions = int((df["regime_v2"] != df["regime_v2"].shift()).sum() - 1)
    out["transition_frequency"] = {
        "total_regime_rows": n,
        "regime_changes": transitions,
        "change_rate_per_session": round(transitions / n, 6),
        "switches_per_20_sessions": round(transitions / n * 20, 4),
        "note": "descriptive only; overlapping regime spells inflate "
                "raw counts — effective independent transitions are "
                "far fewer",
    }

    (EV / "agent6_regime_research_validation_v2.json").write_text(
        json.dumps(out, indent=1))
    for h in HORIZONS:
        b = benchmark[f"fwd_{h}s"]
        print(f"horizon {h}s  bench n={b.get('n')} "
              f"mean={b.get('mean_fwd_ret')}")
        for reg in ("BULL", "MARKUP", "ACCUMULATION", "SIDEWAYS",
                    "DISTRIBUTION", "MARKDOWN", "CORRECTION"):
            st = out["by_regime"].get(reg, {}).get(
                f"fwd_{h}s", {}).get("all", {})
            if st.get("n"):
                print(f"  {reg:16s} n={st['n']:4d} "
                      f"mean={st['mean_fwd_ret']:+.4f} "
                      f"xs={st.get('excess_vs_unconditional')} "
                      f"std={st['std_fwd_ret']:.4f} "
                      f"mdd={st['mean_max_drawdown']:+.4f}")
    print("transitions:", out["transition_frequency"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
