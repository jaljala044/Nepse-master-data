#!/usr/bin/env python3
"""Agent-6 L4/T13: frozen-engine regime behavior analysis.

Walk-forward, point-in-time evaluation of regime_v3 labels — no
weight/threshold changes, no look-ahead. Measures:

- classification stability: persistence, run lengths, churn
- false transitions: A->B->A reverts within k sessions
- transition matrix and per-regime transition rates
- detection delay: sessions between an index 20-session return
  sign/magnitude event and the regime label reflecting it
- sensitivity to incomplete evidence: Monte-Carlo dropout of
  breadth input rows (documented perturbation, not a scoring
  change) measuring label flip rate on the evaluation tail

All outputs RESEARCH_ONLY; admitted_records=0.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-03"
REVERT_WINDOW = 5
DELAY_THRESHOLD = 0.05  # |20-session NEPSE return| event


def transition_stats(g):
    labels = g["regime_v2"].tolist()
    dates = g["date"].tolist()
    # transition matrix
    tm = {}
    for a, b in zip(labels, labels[1:]):
        tm.setdefault(a, {}).setdefault(b, 0)
        tm[a][b] += 1
    # run lengths
    runs = []
    cur, n = labels[0], 1
    for l in labels[1:]:
        if l == cur:
            n += 1
        else:
            runs.append((cur, n))
            cur, n = l, 1
    runs.append((cur, n))
    run_df = pd.DataFrame(runs, columns=["regime", "length"])
    # false reverts: A->B->A within REVERT_WINDOW sessions
    false_rev = 0
    total_trans = 0
    for i in range(1, len(labels) - 1):
        if labels[i] != labels[i - 1]:
            total_trans += 1
            for j in range(i + 1, min(i + 1 + REVERT_WINDOW,
                                      len(labels))):
                if labels[j] == labels[i - 1]:
                    false_rev += 1
                    break
                if labels[j] != labels[i]:
                    break
    persistence = float((g["regime_v2"]
                         == g["regime_v2"].shift()).mean())
    return {
        "transition_matrix": tm,
        "run_length": run_df.groupby("regime")["length"]
        .agg(["count", "mean", "median", "max"]).to_dict("index"),
        "runs_shorter_than_5": int((run_df["length"] < 5).sum()),
        "total_runs": int(len(run_df)),
        "transitions": total_trans,
        "false_reverts_within_5": false_rev,
        "false_revert_rate": round(false_rev / total_trans, 4)
        if total_trans else None,
        "label_persistence": round(persistence, 4),
    }


def detection_delay(g, nepse):
    """For each NEPSE 20-session return crossing +/-5%, measure
    sessions until the regime label next changes (proxy for
    detection delay of trend shifts)."""
    ret20 = nepse.pct_change(20)
    events = []
    prev_sign = 0
    for d in g["date"]:
        r = ret20.get(d)
        if r is None or pd.isna(r):
            continue
        sign = 1 if r > DELAY_THRESHOLD else \
            (-1 if r < -DELAY_THRESHOLD else 0)
        if sign != 0 and sign != prev_sign:
            events.append((d, sign))
        prev_sign = sign if sign != 0 else prev_sign
    labels = dict(zip(g["date"], g["regime_v2"]))
    dates = list(g["date"])
    delays = []
    for d, sign in events:
        i = dates.index(d)
        before = labels.get(d)
        for j in range(i + 1, len(dates)):
            if labels[dates[j]] != before:
                delays.append({"event_date": d, "sign": sign,
                               "delay_sessions": j - i,
                               "from": before, "to": labels[dates[j]]})
                break
    if not delays:
        return {"events": len(events), "delays": []}
    dd = pd.DataFrame(delays)
    return {
        "events": len(events),
        "median_delay_sessions": float(dd["delay_sessions"].median()),
        "mean_delay_sessions": float(dd["delay_sessions"].mean()),
        "p90_delay_sessions": float(dd["delay_sessions"]
                                    .quantile(0.9)),
        "delays": delays[-50:],
    }


def sensitivity(g, breadth, nepse_dates_idx, n_iter=8, drop=0.10,
                seed=7):
    """Monte-Carlo: randomly drop `drop` fraction of breadth rows in
    the last 120 sessions, recompute pct_above50 proxy and observe
    regime label flips vs baseline on the tail. Uses engine's own
    regime_v2 on perturbed breadth (frozen code, research call)."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import agent6_market_regime_engine as eng
    view = eng.load_eligible_view()
    base_labels = dict(zip(g["date"], g["regime_v2"]))
    tail = g["date"].tolist()[-120:]
    rng = np.random.default_rng(seed)
    flips = []
    bidx = breadth.set_index("trade_date")
    for it in range(n_iter):
        bmod = breadth.copy()
        mask_dates = rng.choice(tail, size=max(1, int(len(tail)
                                               * drop)),
                                replace=False)
        # simulate incomplete evidence: degrade breadth aggregates
        # on dropped dates (missing -> engine treats as unavailable)
        for d in mask_dates:
            if d in bidx.index:
                bidx.loc[d, "pct_above50"] = np.nan
                bidx.loc[d, "pct_above20"] = np.nan
                bidx.loc[d, "dma50_coverage"] = np.nan
        bmod = bidx.reset_index()
        gmod, _ = eng.regime_v2(view, bmod, write=False)
        gl = dict(zip(gmod["date"], gmod["regime_v2"]))
        for d in tail:
            if gl.get(d) != base_labels.get(d):
                flips.append({"iter": it, "date": d,
                              "base": base_labels.get(d),
                              "perturbed": gl.get(d)})
    per_date = {}
    for f in flips:
        per_date[f["date"]] = per_date.get(f["date"], 0) + 1
    return {
        "iterations": n_iter, "drop_fraction": drop,
        "tail_sessions": len(tail),
        "total_label_flips": len(flips),
        "dates_affected": len(per_date),
        "max_flips_on_single_date": max(per_date.values())
        if per_date else 0,
        "flip_rate_per_eval": round(len(flips)
                                    / (n_iter * len(tail)), 4),
        "note": "perturbation drops breadth aggregates on random "
                "tail dates; engine code unmodified",
    }


def main():
    g = pd.read_csv(EV / f"agent6_market_regime_v3_2026-12-01.csv")
    nepse = pd.read_csv(EV / f"agent6_market_health_inputs_v2_2026-12-01.csv")
    nepse = nepse.set_index("date")["nepse_close"] \
        if "nepse_close" in nepse.columns else None
    if nepse is None:
        # fallback: index view NEPSE close
        v = pd.read_csv(ROOT / "research/sector_index/"
                        "sector_index_research_view_2015_2026.csv")
        nepse = v[v["sector"] == "NEPSE Index"].set_index("date")["close"]
    ts = transition_stats(g)
    dd = detection_delay(g, nepse)
    breadth = pd.read_csv(EV / f"agent6_breadth_intelligence_v3_2026-12-01.csv")
    sens = sensitivity(g, breadth, None)
    out = {
        "artifact": "agent6_regime_stability_analysis",
        "version": "l4", "generated": STAMP,
        "label": "RESEARCH_ONLY", "admitted_records": 0,
        "regime_rows": len(g),
        "date_range": [g["date"].min(), g["date"].max()],
        "transition_stats": ts,
        "detection_delay": dd,
        "incomplete_evidence_sensitivity": sens,
        "regime_counts": g["regime_v2"].value_counts().to_dict(),
        "restrictions": [
            "frozen engine 96265d39 unmodified — analysis only",
            "no weight/threshold changes; Agent-2 approval required "
            "for any scoring change",
            "sensitivity perturbation is diagnostic, not a proposal",
        ],
    }
    (EV / f"agent6_regime_stability_analysis_{STAMP}.json").write_text(
        json.dumps(out, indent=1, default=str))
    print(json.dumps({"transitions": ts["transitions"],
                      "false_revert_rate":
                          ts["false_revert_rate"],
                      "persistence": ts["label_persistence"],
                      "delay": {k: dd[k] for k in dd
                                if k != "delays"},
                      "sensitivity": {k: sens[k] for k in sens
                                      if k != "note"}},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
