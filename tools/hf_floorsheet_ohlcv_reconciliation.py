"""Reconcile HF floorsheet contract rates vs Chukul OHLC bars.

Streams the 603 pinned HF floorsheet daily files (2024-01-02..2026-08-26,
data/staging/hf_floorsheet/*.csv.gz), aggregates per-symbol session
rate-min/max/first/last + quantity, and compares against the Chukul
historydata extract (evidence/admission_source_chukul_<stamp>.csv) on
matching (symbol, trade_date).

Review-only quantification for N2: measures how often contract-level
floorsheet extremes reproduce archive OHLC. No admission effect.
"""
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

HF_DIR = Path("data/staging/hf_floorsheet")
CHUKUL_CSV = Path("evidence/admission_source_chukul_2026-11-29.csv")
OUT_JSON = Path("evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.json")
OUT_CSV = Path("evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.csv")


def floorsheet_ohlcv():
    """Yield (symbol, date, o, h, l, c, qty) per file (one session each)."""
    for path in sorted(HF_DIR.glob("*.csv.gz")):
        day = path.name[:10]
        agg = {}
        order = []
        with gzip.open(path, "rt", newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = (r.get("stock_symbol") or "").strip()
                try:
                    rate = float(r["rate"]); qty = float(r["quantity"])
                except (KeyError, TypeError, ValueError):
                    continue
                a = agg.get(sym)
                if a is None:
                    agg[sym] = [rate, rate, rate, rate, qty]  # o,h,l,c via first/max/min/last + qty
                    order.append(sym)
                else:
                    a[0] = min(a[0], rate)   # low
                    a[1] = max(a[1], rate)   # high
                    a[2] = rate              # last seen ~ close proxy (file order)
                    a[4] += qty
        for sym in order:
            a = agg[sym]
            yield sym, day, a[2], a[1], a[0], a[2], int(a[4])


def main():
    # index chukul bars
    chukul = {}
    with open(CHUKUL_CSV, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            def _f(v):
                try: return float(v)
                except (TypeError, ValueError): return None
            co, ch, cl, cc, cv = (_f(r["open"]), _f(r["high"]), _f(r["low"]),
                                  _f(r["close"]), _f(r["volume"]))
            if None in (co, ch, cl, cc):
                continue
            chukul[(r["symbol"], r["trade_date"])] = (
                co, ch, cl, cc, cv if cv is not None else -1)
    stats = defaultdict(int)
    out_rows = []
    for sym, day, o, h, l, c, q in floorsheet_ohlcv():
        cb = chukul.get((sym, day))
        if cb is None:
            stats["floorsheet_only"] += 1
            continue
        co, ch, cl, cc, cv = cb
        rec = {
            "symbol": sym, "date": day,
            "fs_open": o, "fs_high": h, "fs_low": l, "fs_close": c, "fs_qty": q,
            "chukul_open": co, "chukul_high": ch, "chukul_low": cl,
            "chukul_close": cc, "chukul_volume": cv,
        }
        # floorsheet has no open/close semantics (rate range + qty); compare
        # high/low extremes and volume
        hi_ok = abs(h - ch) < 0.005
        lo_ok = abs(l - cl) < 0.005
        vol_ok = abs(q - cv) < 1
        rec.update(high_match=hi_ok, low_match=lo_ok, volume_match=vol_ok,
                   all_extremes_match=hi_ok and lo_ok)
        key = ("both_high_low", hi_ok and lo_ok)
        stats[f"joined_{key[0]}"] += 1
        stats[f"high_match_{hi_ok}"] += 1
        stats[f"low_match_{lo_ok}"] += 1
        stats[f"volume_match_{vol_ok}"] += 1
        out_rows.append(rec)
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()) if out_rows else
                           ["symbol", "date"])
        w.writeheader(); w.writerows(out_rows)
    summary = {
        "kind": "hf_floorsheet_ohlcv_reconciliation",
        "floorsheet_dir": str(HF_DIR), "chukul_source": str(CHUKUL_CSV),
        "stats": dict(stats), "joined_rows": len(out_rows),
        "note": ("floorsheet open/close are first/last contract-rate proxies; "
                 "comparison uses high/low extremes and volume only"),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    sys.exit(main())
