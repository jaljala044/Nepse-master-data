"""P11.3 — broker-summary vs floorsheet checksum audit.

For sampled dates, verify per-symbol:
  sum(broker buy_quantity) == sum(broker sell_quantity)
      == floorsheet total Quantity for that symbol/date.

broker_daily was derived from the same floorsheet tape, so this is a
pipeline-integrity checksum (aggregation correctness), not independent
verification. Sample = every Nth date with both inputs present.
"""
import csv
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FS_GLOB = "data/staging/kaggle_floorsheet/NEPSE_data/*/*_floorsheet.csv"
BROKER_GLOB = "verified/broker/daily/broker_daily_*.csv"
OUT_JSON = Path("reports/broker_floorsheet_checksum_2026-11-29.json")
SAMPLE_EVERY = 120  # ~ every 120th eligible date
MAX_DATES = 30


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def fs_volumes(day):
    """{symbol: total_quantity} from the kaggle floorsheet file."""
    y = day[:4]
    cand = list(ROOT.glob(
        f"data/staging/kaggle_floorsheet/NEPSE_data/{y}/*{day[5:7]}_{day[8:10]}_floorsheet.csv"))
    if not cand:
        return None
    vol = defaultdict(float)
    with open(cand[0], newline="", encoding="utf-8-sig",
              errors="replace") as f:
        for r in csv.DictReader(f):
            sym = (r.get("Symbol") or "").strip().upper()
            q = _f(r.get("Quantity")) or 0.0
            vol[sym] += q
    return vol


def broker_volumes(day):
    """{symbol: (sum_buy, sum_sell)} from broker daily year file."""
    y = day[:4]
    p = ROOT / f"verified/broker/daily/broker_daily_{y}.csv"
    if not p.exists():
        return None
    buy = defaultdict(float)
    sell = defaultdict(float)
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r.get("date") or "")[:10] != day:
                continue
            sym = r["symbol"]
            buy[sym] += _f(r.get("buy_quantity")) or 0.0
            sell[sym] += _f(r.get("sell_quantity")) or 0.0
    return buy, sell


def main():
    # eligible dates = floorsheet files whose year has a broker file
    years = {p.name[-8:-4] for p in ROOT.glob(BROKER_GLOB)}
    dates = []
    for p in sorted(ROOT.glob(FS_GLOB)):
        day = p.name[:4] + "-" + p.name[5:7] + "-" + p.name[8:10]
        if day[:4] in years:
            dates.append(day)
    sample = dates[::SAMPLE_EVERY][:MAX_DATES]
    results = []
    for i, day in enumerate(sample):
        fv = fs_volumes(day)
        bv = broker_volumes(day)
        if fv is None or bv is None:
            results.append({"date": day, "status": "MISSING_INPUT"})
            continue
        buy, sell = bv
        syms = set(fv) | set(buy) | set(sell)
        mism = []
        for s in syms:
            fqty = fv.get(s, 0.0)
            bqty = buy.get(s, 0.0)
            sqty = sell.get(s, 0.0)
            if abs(fqty - bqty) > 0.5 or abs(fqty - sqty) > 0.5 \
                    or abs(bqty - sqty) > 0.5:
                mism.append({"symbol": s, "fs": fqty, "buy": bqty,
                             "sell": sqty})
        results.append({
            "date": day, "status": "OK" if not mism else "MISMATCH",
            "symbols": len(syms), "mismatch_count": len(mism),
            "mismatches": mism[:20],
        })
        print(f"[{i+1}/{len(sample)}] {day}: {results[-1]['status']} "
              f"({len(syms)} syms, {len(mism)} mism)", flush=True)
    ok = sum(1 for r in results if r["status"] == "OK")
    OUT_JSON.write_text(json.dumps({
        "generated_at": "2026-11-29",
        "sample_every": SAMPLE_EVERY, "max_dates": MAX_DATES,
        "dates_tested": len(results), "dates_ok": ok,
        "results": results,
        "note": ("aggregation checksum only — broker daily derives from "
                 "the same floorsheet tape; not independent verification"),
    }, indent=2))
    print(f"OK {ok}/{len(results)}")


if __name__ == "__main__":
    main()
