"""Floorsheet presence + derived OHLCV for pre-2024 gap keys.

Scans the staged Kaggle historical floorsheet
(`data/staging/kaggle_floorsheet/NEPSE_data/YYYY/YYYY_MM_DD_floorsheet.csv`,
2014-05-05 -> 2026-04-29) for every gap-key whose presence class was
`PRE_2024_NO_FLOORSHEET_SOURCE` and whose date has a staged file.

Emits per-key presence class plus raw and board-lot (qty>=10) OHLCV
aggregates. The Kaggle tape has no time column, so open/close use
`Transact. No.` order as the time proxy (documented limitation).

Research-only evidence; admission unchanged.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

PRESENCE = "evidence/gap_key_floorsheet_presence_2026-11-29.csv"
KF_ROOT = "data/staging/kaggle_floorsheet/NEPSE_data"
LOT = 10


def _dec(v):
    try:
        return Decimal(str(v))
    except Exception:
        return None


def kpath(root, day):
    y, m, dd = day.split("-")
    return root / KF_ROOT / y / f"{y}_{m}_{dd}_floorsheet.csv"


def run(root, stamp):
    root = Path(root)
    keys = [r for r in csv.DictReader((root / PRESENCE).open())
            if r["floorsheet_presence_class"] == "PRE_2024_NO_FLOORSHEET_SOURCE"]
    by_date = defaultdict(set)
    meta = {}
    for r in keys:
        by_date[r["trade_date"]].add(r["symbol"])
        meta[(r["symbol"], r["trade_date"])] = r

    out = []
    files_used = set()
    no_file = []
    for day in sorted(by_date):
        p = kpath(root, day)
        if not p.is_file():
            no_file.append(day)
            continue
        files_used.add(str(p.relative_to(root)))
        wanted = by_date[day]
        trades = defaultdict(list)
        with p.open(newline="") as f:
            for t in csv.DictReader(f):
                sym = t.get("Symbol")
                if sym in wanted:
                    trades[sym].append(
                        (int(t["Transact. No."]), int(float(t["Quantity"])),
                         _dec(t["Rate"])))
        for sym in sorted(wanted):
            tl = trades.get(sym)
            if not tl:
                out.append({"symbol": sym, "trade_date": day,
                            "kaggle_class": "NO_FLOORSHEET_TRADES",
                            "lifecycle_state": meta[(sym, day)]["lifecycle_state"],
                            "session_status": meta[(sym, day)]["session_status"]})
                continue
            tl.sort()
            rates = [r for _, _, r in tl]
            lot = [(n, q, r) for n, q, r in tl if q >= LOT]
            lot_rates = [r for _, _, r in lot]
            m = meta[(sym, day)]
            out.append({
                "symbol": sym, "trade_date": day,
                "kaggle_class": "FLOORSHEET_SYMBOL_PRESENT",
                "lifecycle_state": m["lifecycle_state"],
                "session_status": m["session_status"],
                "fs_low": str(min(rates)), "fs_high": str(max(rates)),
                "fs_volume": sum(q for _, q, _ in tl),
                "fs_n_trades": len(tl),
                "fs_open_proxy": str(rates[0]),
                "fs_close_proxy": str(rates[-1]),
                "lot_low": str(min(lot_rates)) if lot_rates else "",
                "lot_high": str(max(lot_rates)) if lot_rates else "",
                "lot_volume": sum(q for _, q, _ in lot),
                "lot_n_trades": len(lot),
            })

    present = sum(1 for r in out if r["kaggle_class"] == "FLOORSHEET_SYMBOL_PRESENT")
    csv_path = root / "evidence" / f"pre2024_kaggle_floorsheet_{stamp}.csv"
    fields = ["symbol", "trade_date", "kaggle_class", "lifecycle_state",
              "session_status", "fs_low", "fs_high", "fs_volume",
              "fs_n_trades", "fs_open_proxy", "fs_close_proxy",
              "lot_low", "lot_high", "lot_volume", "lot_n_trades"]
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    summary = {
        "kind": "pre2024_kaggle_floorsheet_presence", "stamp": stamp,
        "input_keys": len(keys), "unique_dates": len(by_date),
        "floorsheet_files_available": len(by_date) - len(no_file),
        "dates_without_file": no_file,
        "keys_with_floorsheet_trades": present,
        "keys_no_floorsheet_trades": len(out) - present,
        "files_scanned": len(files_used),
        "csv": csv_path.name,
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "note": "Kaggle floorsheet covers 2014-05-05 onward; keys before "
                "that date remain PRE_2024_NO_FLOORSHEET_SOURCE. No time "
                "column: open/close proxies use Transact. No. order.",
        "admitted_records": 0,
    }
    (root / "evidence" /
     f"pre2024_kaggle_floorsheet_{stamp}.json").write_text(
        json.dumps(summary, indent=1) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", default=".")
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=1))


if __name__ == "__main__":
    main()
