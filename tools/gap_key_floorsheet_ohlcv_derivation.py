"""Derive candidate daily OHLCV for gap keys from floorsheet trades.

For every `FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING` key in
`evidence/gap_key_floorsheet_presence_<stamp>.csv`, aggregate that
symbol's floorsheet contracts on the trade date into a candidate OHLCV
row. Emits both raw aggregates and board-lot (qty >= 10) aggregates,
because floorsheet extremes are known to include odd-lot prints
(`evidence/odd_lot_low_reconciliation_2026-11-29.csv`).

Research-only: derived rows are evidence for review, not admission.
"""
import argparse
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

PRESENCE_GLOB = "evidence/gap_key_floorsheet_presence_*.csv"
HF_FS = "data/staging/hf_floorsheet"
YONE_DIRS = ["data/staging/yonepse_floorsheet_gaps",
             "data/staging/yonepse_floorsheet_tail"]
STOCKS_JSON = "data/staging/yonepse_floorsheet_gaps/stocks.json"
LOT = 10


def _load_id2sym(root):
    p = root / STOCKS_JSON
    if not p.is_file():
        return {}
    return {k: v["symbol"] for k, v in json.loads(p.read_text()).items()}


def _dec(v):
    try:
        return Decimal(str(v))
    except Exception:
        return None


def aggregate(trades):
    """trades: list of (time, qty, rate). Returns raw + lot-filtered OHLCV."""
    trades = sorted(trades, key=lambda t: t[0])
    qtys = [t[1] for t in trades]
    rates = [t[2] for t in trades]
    lot = [(t, q, r) for t, q, r in trades if q >= LOT]
    def agg(rows):
        if not rows:
            return {}
        ts = sorted(rows, key=lambda t: t[0])
        rs = [r for _, _, r in ts]
        return {
            "open": str(rs[0]), "high": str(max(rs)),
            "low": str(min(rs)), "close": str(rs[-1]),
            "volume": sum(q for _, q, _ in ts),
            "amount": str(sum((q * r for _, q, r in ts), Decimal(0))),
            "n_trades": len(ts),
        }
    return agg(trades), agg(lot)


def run(root, stamp):
    root = Path(root)
    presence = sorted(root.glob(PRESENCE_GLOB))[-1]
    keys = [r for r in csv.DictReader(presence.open())
            if r["floorsheet_presence_class"]
            == "FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING"]
    by_date = defaultdict(set)
    meta = {}
    for r in keys:
        by_date[r["trade_date"]].add(r["symbol"])
        meta[(r["symbol"], r["trade_date"])] = r

    out_rows = []
    missing_file = []
    id2sym = _load_id2sym(root)
    for day in sorted(by_date):
        wanted = by_date[day]
        trades = defaultdict(list)
        fs_path = root / HF_FS / f"{day}.csv.gz"
        used = None
        if fs_path.is_file():
            used = fs_path.name
            with gzip.open(fs_path, "rt", newline="") as f:
                for r in csv.DictReader(f):
                    sym = r["stock_symbol"]
                    if sym in wanted:
                        trades[sym].append(
                            (r["time"], int(r["quantity"]),
                             _dec(r["rate"])))
        else:
            ypath = None
            for d in YONE_DIRS:
                cand = root / d / f"{day}.json"
                if cand.is_file():
                    ypath = cand
                    break
            if ypath is None:
                missing_file.append(day)
                continue
            used = ypath.name
            doc = json.loads(ypath.read_text())
            for t in doc.get("transactions", []):
                sym = id2sym.get(str(t[1]))
                if sym in wanted:
                    trades[sym].append(
                        (str(t[7] or ""), int(t[4]), _dec(t[5])))
        for sym in sorted(wanted):
            tl = trades.get(sym)
            if not tl:
                continue
            raw, lotagg = aggregate(tl)
            m = meta[(sym, day)]
            out_rows.append({
                "symbol": sym, "trade_date": day,
                "lifecycle_state": m["lifecycle_state"],
                "session_status": m["session_status"],
                "derived_open": raw["open"], "derived_high": raw["high"],
                "derived_low": raw["low"], "derived_close": raw["close"],
                "derived_volume": raw["volume"],
                "derived_amount": raw["amount"],
                "n_trades": raw["n_trades"],
                "lot_open": lotagg.get("open", ""),
                "lot_high": lotagg.get("high", ""),
                "lot_low": lotagg.get("low", ""),
                "lot_close": lotagg.get("close", ""),
                "lot_volume": lotagg.get("volume", ""),
                "lot_n_trades": lotagg.get("n_trades", ""),
                "floorsheet_file": used,
                "status": "DERIVED_OHLCV_FROM_FLOORSHEET_TRADES",
            })

    ev = root / "evidence"
    csv_path = ev / f"gap_key_floorsheet_derived_ohlcv_{stamp}.csv"
    fields = list(out_rows[0]) if out_rows else []
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    summary = {
        "kind": "gap_key_floorsheet_ohlcv_derivation", "stamp": stamp,
        "presence_input": presence.name,
        "gap_keys": len(keys), "dates": len(by_date),
        "derived_rows": len(out_rows),
        "missing_floorsheet_files": missing_file,
        "csv": csv_path.name,
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "note": "Derived from HF floorsheet contract tape; raw aggregates "
                "include odd-lot prints, lot_* columns exclude qty<10. "
                "Review-only evidence; admission unchanged.",
        "admitted_records": 0,
    }
    (ev / f"gap_key_floorsheet_derived_ohlcv_{stamp}.json").write_text(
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
