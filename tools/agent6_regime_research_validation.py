#!/usr/bin/env python3
"""Agent-6 regime research validation (RESEARCH_ONLY).

Evaluates descriptive regime/risk/exposure classifications against
subsequent NEPSE index outcomes on the certified session grid.
Chronological development/holdout partition; all features are
point-in-time (engine guarantees prefix invariance) so no future-data
leakage enters the labels. This is NOT predictive validation and NOT
backtesting — predictive validation remains BLOCKED_EXTERNAL pending
Agent-3 certified eligible history. Results labelled RESEARCH_ONLY.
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


def load_index_closes() -> pd.Series:
    """Eligible NEPSE Index closes on verified sessions (same view the
    engine uses, restricted to NEPSE Index)."""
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
               & view.apply(lambda r: (r["date"], r["sector"]) in ok, axis=1)]
    idx = idx.sort_values("date").drop_duplicates("date")
    return pd.Series(idx["close"].values, index=idx["date"].values)


def forward_stats(closes: pd.Series, dates: list, h: int) -> dict:
    """Forward h-session return and adverse excursion per date."""
    rets, adverse, valid = [], [], 0
    pos = {d: i for i, d in enumerate(closes.index)}
    vals = closes.values
    for d in dates:
        i = pos.get(d)
        if i is None or i + h >= len(vals):
            continue
        entry = vals[i]
        if not entry or entry <= 0:
            continue
        valid += 1
        rets.append(vals[i + h] / entry - 1.0)
        window = vals[i + 1:i + h + 1]
        adverse.append(float(np.min(window) / entry - 1.0))
    if not valid:
        return {"n": 0}
    r = np.array(rets)
    return {
        "n": valid,
        "mean_fwd_ret": round(float(r.mean()), 6),
        "median_fwd_ret": round(float(np.median(r)), 6),
        "pct_positive": round(float((r > 0).mean()), 4),
        "mean_adverse_excursion": round(float(np.mean(adverse)), 6),
        "worst_adverse_excursion": round(float(np.min(adverse)), 6),
    }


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
    df = df[df["regime_v2"].notna()].sort_values("date").reset_index(drop=True)
    n = len(df)
    split_idx = int(n * DEV_FRACTION)
    df["partition"] = ["dev"] * split_idx + ["holdout"] * (n - split_idx)

    out = {
        "artifact": "agent6_regime_research_validation",
        "version": "v1", "generated": "2026-12-02",
        "label": "RESEARCH_ONLY",
        "predictive_validation": "BLOCKED_EXTERNAL (Agent-3 certified data)",
        "methodology": {
            "forward_return": "NEPSE Index close[t+h]/close[t]-1 on "
                              "verified session grid, eligible GEOMETRY_OK "
                              "NEPSE Index rows only",
            "adverse_excursion": "min close[t+1..t+h]/close[t]-1",
            "partition": f"chronological dev {DEV_FRACTION:.0%} / "
                         f"holdout {1-DEV_FRACTION:.0%}; labels are "
                         "point-in-time (prefix-invariant engine)",
            "leakage_control": "no feature uses data after decision date; "
                               "forward outcomes computed only for "
                               "evaluation, never fed back",
        },
        "dataset": {
            "rows": n, "dev_rows": split_idx, "holdout_rows": n - split_idx,
            "date_range": [df["date"].min(), df["date"].max()],
            "regime_counts": df["regime_v2"].value_counts().to_dict(),
        },
        "by_regime": {},
        "by_risk_level": {},
        "by_exposure_rule": {},
        "breadth_divergence": {},
        "transition_frequency": {},
    }

    for horizon in HORIZONS:
        key = f"fwd_{horizon}s"
        for regime_name in sorted(df["regime_v2"].unique()):
            sub = df[df["regime_v2"] == regime_name]
            entry = out["by_regime"].setdefault(regime_name, {})
            entry[key] = {
                "all": forward_stats(closes, list(sub["date"]), horizon),
                "dev": forward_stats(
                    closes, list(sub.loc[sub["partition"] == "dev", "date"]),
                    horizon),
                "holdout": forward_stats(
                    closes, list(sub.loc[sub["partition"] == "holdout",
                                             "date"]), horizon),
            }
        for level in sorted(df["risk_level"].dropna().unique()):
            sub = df[df["risk_level"] == level]
            entry = out["by_risk_level"].setdefault(level, {})
            entry[key] = forward_stats(closes, list(sub["date"]), horizon)
        for rule in sorted(df["exposure_rule"].dropna().unique()):
            sub = df[df["exposure_rule"] == rule]
            entry = out["by_exposure_rule"].setdefault(rule, {})
            entry[key] = forward_stats(closes, list(sub["date"]), horizon)
        # breadth divergence proxy: index up vs breadth down days
        div = df[(df["ad_ratio"] < 1.0) & (df["pct_above50"] < 0.5)]
        out["breadth_divergence"][key] = forward_stats(
            closes, list(div["date"]), horizon)

    # regime transition frequency (descriptive)
    transitions = (df["regime_v2"] != df["regime_v2"].shift()).sum() - 1
    out["transition_frequency"] = {
        "total_regime_rows": n,
        "regime_changes": int(transitions),
        "change_rate_per_session": round(float(transitions) / n, 6),
        "switches_per_20_sessions": round(float(transitions) / n * 20, 4),
    }

    (EV / "agent6_regime_research_validation_v1.json").write_text(
        json.dumps(out, indent=1))
    # compact console summary
    for h in HORIZONS:
        print(f"horizon {h}s:")
        for reg in ("BULL", "MARKUP", "ACCUMULATION", "SIDEWAYS",
                    "DISTRIBUTION", "MARKDOWN", "CORRECTION"):
            st = out["by_regime"].get(reg, {}).get(f"fwd_{h}s", {}).get("all", {})
            if st.get("n"):
                print(f"  {reg:16s} n={st['n']:5d} "
                      f"mean={st['mean_fwd_ret']:+.4f} "
                      f"pos={st['pct_positive']:.2f} "
                      f"adv={st['mean_adverse_excursion']:+.4f}")
    print("transitions:", out["transition_frequency"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
