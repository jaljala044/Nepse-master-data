"""Pre-2024 gap-key floorsheet presence + HLCV derivation.

Joins `evidence/gap_key_floorsheet_presence_<stamp>.csv` rows classified
`PRE_2024_NO_FLOORSHEET_SOURCE` against the staged NEPSE historical
floorsheet archive (`data/staging/nepse_historical_floorsheet/YYYY/
YYYY_MM_DD_floorsheet.csv`, 2,678 sessions 2014-05-05..2026-04-29,
manifest `evidence/historical_floorsheet_manifest_2026-11-29.json`).

For each gap key whose date has a floorsheet file, aggregates that
symbol's contracts into high/low/volume/amount plus first/last rate in
file order. The historical schema has no timestamps, so open/close are
file-order proxies only — emitted as `fs_first_rate`/`fs_last_rate`, not
claimed as open/close.

Research-only evidence; admitted_records stays 0.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

PRESENCE_GLOB = "evidence/gap_key_floorsheet_presence_*.csv"
FS_GLOB = "data/staging/nepse_historical_floorsheet/*/*.csv"
OUT_CSV = "evidence/pre2024_gap_floorsheet_hlc_2026-11-29.csv"
OUT_JSON = "evidence/pre2024_gap_floorsheet_hlc_2026-11-29.json"
FIELDS = ["symbol", "trade_date", "n_trades", "fs_first_rate", "fs_high",
          "fs_low", "fs_last_rate", "volume", "amount", "floorsheet_file"]


def date_of(path):
    b = path.name[:10]  # YYYY_MM_DD
    return f"{b[0:4]}-{b[5:7]}-{b[8:10]}"


def run(root):
    root = Path(root)
    pres = sorted(root.glob(PRESENCE_GLOB))
    if not pres:
        raise SystemExit("no gap_key_floorsheet_presence file")
    keys = [r for r in csv.DictReader(open(pres[-1], newline=""))
            if r.get("floorsheet_presence_class") == "PRE_2024_NO_FLOORSHEET_SOURCE"]
    need = defaultdict(set)  # date -> symbols
    for r in keys:
        need[r["trade_date"]].add(r["symbol"])

    found = {}   # (symbol,date) -> agg
    scanned = 0
    for path in sorted(root.glob(FS_GLOB)):
        day = date_of(path)
        syms = need.get(day)
        if not syms:
            continue
        scanned += 1
        agg = {}
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = (r.get("Symbol") or "").strip()
                if sym not in syms:
                    continue
                try:
                    qty = Decimal(r["Quantity"]); rate = Decimal(r["Rate"])
                except Exception:
                    continue
                a = agg.get(sym)
                if a is None:
                    agg[sym] = {"first": rate, "last": rate,
                                "high": rate, "low": rate,
                                "qty": qty, "amount": qty * rate, "n": 1}
                else:
                    a["last"] = rate
                    a["high"] = max(a["high"], rate)
                    a["low"] = min(a["low"], rate)
                    a["qty"] += qty
                    a["amount"] += qty * rate
                    a["n"] += 1
        for sym, a in agg.items():
            found[(sym, day)] = (a, path.name)

    out_rows = []
    for r in keys:
        hit = found.get((r["symbol"], r["trade_date"]))
        if not hit:
            continue
        a, fname = hit
        out_rows.append({
            "symbol": r["symbol"], "trade_date": r["trade_date"],
            "n_trades": a["n"], "fs_first_rate": str(a["first"]),
            "fs_high": str(a["high"]), "fs_low": str(a["low"]),
            "fs_last_rate": str(a["last"]), "volume": str(a["qty"]),
            "amount": str(a["amount"]), "floorsheet_file": fname})

    out = root / OUT_CSV
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader(); w.writerows(out_rows)
    stats = {
        "kind": "pre2024_gap_floorsheet_hlc", "stamp": "2026-11-29",
        "pre2024_keys": len(keys),
        "dates_with_files_scanned": scanned,
        "keys_with_symbol_trades": len(out_rows),
        "keys_no_symbol_trades": len(keys) - len(out_rows),
        "csv": OUT_CSV,
        "csv_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "admitted_records": 0,
        "note": ("Historical floorsheet schema has no timestamps; "
                 "fs_first/fs_last are file-order proxies, not open/close."),
    }
    (root / OUT_JSON).write_text(json.dumps(stats, indent=2) + "\n")
    return stats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    a = p.parse_args()
    print(json.dumps(run(a.root), indent=2))


if __name__ == "__main__":
    main()
