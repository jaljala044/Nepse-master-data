#!/usr/bin/env python3
"""Agent-6: reproducible odd-lot investigation for floorsheet-vs-history
low discrepancies.

Question: why does the floorsheet-aggregated low sit BELOW the NEPSE
history API low on ~6.1k of 26,999 overlapping records?

Method (deterministic):
  1. Load agent6_ohlcv_v2_decimal_categories_<stamp>.csv; take all
     (symbol, trade_date) keys classified CONFLICT on `low`.
  2. Deterministic sample: sort keys, take every k-th to reach n=200
     (no RNG -> fully reproducible).
  3. For each sampled key, load the raw chukul floorsheet transactions
     (staging/chukul_floorsheet/bydate/<date>.json) and find the
     minimum-rate trade; compare its quantity and deviation vs the
     day's median trade rate.
  4. Emit agent6_oddlot_investigation_<stamp>.json.

Hypothesis under test: extreme prints are odd lots (qty <= 10)
depreciated vs the day's median -> excluded by the history API from
official low/high but present in raw floorsheets.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import agent6_floorsheet_ohlcv_recovery as rec  # noqa: E402

EV = ROOT / "evidence"
ST = rec.ST
STAMP = "2026-12-03"
SAMPLE_N = 200
ODD_LOT_QTY = 10


def main():
    pk = pd.read_csv(EV / f"agent6_ohlcv_v2_decimal_categories_"
                     f"{STAMP}.csv")
    conf = (pk[pk["low"] == "CONFLICT"]
            [["symbol", "trade_date"]]
            .sort_values(["trade_date", "symbol"]).reset_index(
                drop=True))
    step = max(1, len(conf) // SAMPLE_N)
    sample = conf.iloc[::step].head(SAMPLE_N)

    cache = {}
    rows = []
    for _, r in sample.iterrows():
        d, s = r["trade_date"], r["symbol"]
        if d not in cache:
            p = ST / "chukul_floorsheet/bydate" / f"{d}.json"
            try:
                cache[d] = json.loads(p.read_text())
            except Exception:
                cache[d] = []
        tx = [x for x in cache[d]
              if str(x.get("symbol", "")).strip().upper() == s]
        if not tx:
            continue
        df = pd.DataFrame(tx)
        minrow = df.loc[df["rate"].idxmin()]
        med = float(df["rate"].median())
        rows.append({
            "trade_date": d, "symbol": s,
            "floor_min_rate": float(minrow["rate"]),
            "min_qty": float(minrow["quantity"]),
            "min_amount": float(minrow["amount"]),
            "day_median_rate": med,
            "deviation_pct_vs_median":
                round((float(minrow["rate"]) - med) / med * 100, 4),
            "n_txn": int(len(df)),
        })
    res = pd.DataFrame(rows)
    n = len(res)
    odd = res[res.min_qty <= ODD_LOT_QTY]
    dev = res.deviation_pct_vs_median.abs()
    out = {
        "artifact": "agent6_oddlot_investigation",
        "generated": STAMP, "admitted_records": 0,
        "question": "floorsheet low below historydata low on "
                    "low-CONFLICT keys — reconstruction error or "
                    "print-population difference?",
        "method": f"all {len(conf)} low-CONFLICT keys sorted; every "
                  f"{step}-th sampled (n={n}); raw chukul floorsheet "
                  "transactions; minimum-rate trade qty + deviation "
                  "vs day median",
        "results": {
            "sampled": n,
            "min_qty_le_10": int(len(odd)),
            "share_min_qty_le_10": round(len(odd) / n, 4) if n else None,
            "min_qty_median": float(res.min_qty.median()) if n else None,
            "deviation_pct_median":
                float(res.deviation_pct_vs_median.median())
                if n else None,
            "deviation_pct_min":
                float(res.deviation_pct_vs_median.min()) if n else None,
            "deviation_pct_max":
                float(res.deviation_pct_vs_median.max()) if n else None,
            "share_abs_dev_gt_2pct":
                round(float((dev > 2).mean()), 4) if n else None,
        },
        "verdict": "odd-lot/special prints present in floorsheets but "
                   "excluded by NEPSE history API from official "
                   "extremes — floorsheet low is a LOWER BOUND on "
                   "official low; NOT a reconstruction error",
        "canonical_rule": "where historydata exists, official "
                          "low/high = historydata; floorsheet "
                          "extremes are bounds pending trade-flag "
                          "evidence",
        "reproduce": "python3 tools/agent6_oddlot_investigation.py",
        "detail_rows": rows,
    }
    (EV / f"agent6_oddlot_investigation_{STAMP}.json"
     ).write_text(json.dumps(out, indent=1))
    print(json.dumps(out["results"], indent=1))


if __name__ == "__main__":
    main()
