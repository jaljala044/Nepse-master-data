"""Odd-lot-adjusted floorsheet vs Chukul low reconciliation.

The HF floorsheet vs Chukul reconciliation
(`evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.csv`) found
1,601/9,670 joined symbol-days where floorsheet_low < chukul_low —
consistent with odd-lot contracts (qty < 10) printing outside the
regular-market range that OHLCV archives record.

This tool re-aggregates only the affected (symbol, date) pairs from the
pinned floorsheet days, once including all contracts and once excluding
qty < 10, and tests whether the adjusted low then equals the Chukul low.
Review-only evidence; admitted_records stays 0.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path

RECON = "evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.csv"
HF_DIR = "data/staging/hf_floorsheet"
ODD_LOT_QTY = 10


def fs_extremes(path, symbols, min_qty):
    """symbol -> min rate over contracts with qty >= min_qty."""
    out = {}
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            sym = (r.get("stock_symbol") or "").strip()
            if sym not in symbols:
                continue
            try:
                qty = float(r.get("quantity") or 0)
                rate = float(r.get("rate") or 0)
            except ValueError:
                continue
            if qty < min_qty:
                continue
            cur = out.get(sym)
            out[sym] = rate if cur is None else min(cur, rate)
    return out


def run(root, stamp):
    root = Path(root)
    recon = list(csv.DictReader(
        io.StringIO((root / RECON).read_text(encoding="utf-8-sig"))))
    misses = [r for r in recon if r["low_match"] == "False"]
    by_day = defaultdict(set)
    chukul_low = {}
    for r in misses:
        by_day[r["date"]].add(r["symbol"])
        chukul_low[(r["symbol"], r["date"])] = float(r["chukul_low"])

    stats = {"miss_rows": len(misses), "days": len(by_day),
             "matched_after_excluding_odd_lot": 0,
             "still_mismatched": 0, "no_adjusted_trades": 0}
    out_rows = []
    for day in sorted(by_day):
        path = root / HF_DIR / f"{day}.csv.gz"
        if not path.is_file():
            for sym in by_day[day]:
                out_rows.append({"symbol": sym, "date": day,
                                 "chukul_low": chukul_low[(sym, day)],
                                 "verdict": "NO_FLOORSHEET_DAY"})
                stats["still_mismatched"] += 1
            continue
        all_low = fs_extremes(path, by_day[day], 0)
        adj_low = fs_extremes(path, by_day[day], ODD_LOT_QTY)
        for sym in sorted(by_day[day]):
            cl = chukul_low[(sym, day)]
            adj = adj_low.get(sym)
            if adj is None:
                v = "NO_REGULAR_TRADES"
                stats["no_adjusted_trades"] += 1
            elif abs(adj - cl) < 1e-9:
                v = "ODD_LOT_EXPLAINS_LOW"
                stats["matched_after_excluding_odd_lot"] += 1
            else:
                v = "STILL_MISMATCHED"
                stats["still_mismatched"] += 1
            out_rows.append({"symbol": sym, "date": day,
                             "chukul_low": cl,
                             "fs_low_all": all_low.get(sym, ""),
                             "fs_low_ex_odd_lot": adj if adj is not None else "",
                             "verdict": v})

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["symbol", "date", "chukul_low",
                                        "fs_low_all", "fs_low_ex_odd_lot",
                                        "verdict"], extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path = root / f"evidence/odd_lot_low_reconciliation_{stamp}.csv"
    csv_path.write_bytes(data)

    summary = {
        "kind": "odd_lot_low_reconciliation", "stamp": stamp,
        "input": RECON, "odd_lot_qty_threshold": ODD_LOT_QTY,
        "stats": stats,
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Review-only. Tests whether excluding qty<10 contracts "
                "from floorsheet extremes reconciles the 1,601 "
                "floorsheet_low < chukul_low misses.",
    }
    sum_path = root / f"evidence/odd_lot_low_reconciliation_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)), **stats}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
