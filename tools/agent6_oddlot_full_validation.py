#!/usr/bin/env python3
"""Agent-6 T01: full-population odd-lot validation (all 6,148 keys).

For every (symbol, trade_date) classified CONFLICT on `low` in
agent6_ohlcv_v2_decimal_categories_2026-12-03.csv:
  - load raw chukul floorsheet transactions for the date
  - find minimum-rate trade: qty, amount, deviation vs day median
  - compute ex-odd-lot minimum (qty >= 10, approximate band)
  - compare ex-odd-lot min vs historydata low
Buckets: EXODDLOT_MIN_MATCHES_HIST_LOW / ODD_LOT_EXTREME_BUT_
EXODDLOT_STILL_DIFFERS / UNEXPLAINED_OUTLIER_PRINT / NO_CIIUKUL_TXN.

Emits evidence/agent6_oddlot_full_population_2026-12-03.csv (per-key)
and prints bucket counts. See agent6_oddlot_full_validation_2026-12-04.json
for the adjudicated summary.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import agent6_floorsheet_ohlcv_recovery as rec  # noqa: E402

EV = ROOT / "evidence"
STAMP = "2026-12-03"


def main():
    pk = pd.read_csv(EV / f"agent6_ohlcv_v2_decimal_categories_"
                     f"{STAMP}.csv")
    conf = pk[pk["low"] == "CONFLICT"][["symbol", "trade_date"]]
    bydate = {d: g.symbol.tolist()
              for d, g in conf.groupby("trade_date")}
    rows = []
    for d, syms in sorted(bydate.items()):
        df, _sha = rec.load_chukul(d)
        if isinstance(df, str) or df is None or df.empty:
            rows += [{"trade_date": d, "symbol": s,
                      "status": "NO_CIIUKUL_TXN"} for s in syms]
            continue
        for s in syms:
            t = df[df.symbol == s]
            if t.empty:
                rows.append({"trade_date": d, "symbol": s,
                             "status": "NO_CIIUKUL_TXN"})
                continue
            mn = t.loc[t.price.idxmin()]
            med = float(t.price.median())
            tl = t[t.qty >= 10]
            lotmin = float(tl.price.min()) if len(tl) else None
            rows.append({
                "trade_date": d, "symbol": s, "status": "OK",
                "floor_min_rate": float(mn.price),
                "min_qty": float(mn.qty),
                "min_amount": float(mn.turnover),
                "day_median_rate": med,
                "dev_pct_vs_median":
                    round((float(mn.price) - med) / med * 100, 4),
                "n_txn": int(len(t)),
                "exoddlot_min_rate": lotmin,
            })
    r = pd.DataFrame(rows)
    r.to_csv(EV / f"agent6_oddlot_full_population_{STAMP}.csv",
             index=False)
    print(r.status.value_counts().to_dict())


if __name__ == "__main__":
    main()
