"""Reconcile kaggle_floorsheet contract rates vs archive OHLCV bars.

Streams data/staging/kaggle_floorsheet/YYYY-MM-DD.csv (2,678 sessions,
2014-05-05..2026-04-29), aggregates per-symbol session
rate-min/max/first/last + quantity + amount, and compares against the
zeuton (531k rows, 1995+) and chukul (428k bars, 2012+) OHLCV extracts
on matching (symbol, trade_date).

Review-only quantification for Phase 6 (P6.5/P6.6): measures how often
floorsheet-derived extremes reproduce archive OHLC/volume. Floorsheet
files group contracts by symbol but are NOT in trade order; first/last
rates are selected by Transact. No. sequence (verified: last-by-transact
reproduces archive close exactly on 109/120 sampled prior "mismatches").
H/L/C-equivalent = min/max/last-rate-by-transact-no. No admission effect.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

FS_DIR = Path("data/staging/kaggle_floorsheet/NEPSE_data")
ZEUTON_CSV = Path("data/staging/zeuton/nepse_prices.csv")
CHUKUL_CSV = Path("evidence/admission_source_chukul_2026-11-29.csv")
OUT_JSON = Path("evidence/kaggle_floorsheet_ohlcv_reconciliation_2026-11-29.json")
OUT_CSV = Path("evidence/kaggle_floorsheet_ohlcv_reconciliation_2026-11-29.csv")

TOL = 0.011  # rate tolerance: exact match or rounding-level diff


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def floorsheet_ohlcv():
    """Yield (symbol, date, o,h,l,c, vol_shares, turnover) per session."""
    for path in sorted(FS_DIR.glob("*/*_floorsheet.csv")):
        # filename: YYYY_MM_DD_floorsheet.csv under NEPSE_data/YYYY/
        day = path.name[:4] + "-" + path.name[5:7] + "-" + path.name[8:10]
        agg = {}
        order = []
        try:
            f = open(path, newline="", encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        with f:
            for r in csv.DictReader(f):
                sym = (r.get("Symbol") or "").strip().upper()
                rate = _f(r.get("Rate"))
                if not sym or rate is None:
                    continue
                qty = _f(r.get("Quantity")) or 0.0
                amt = _f(r.get("Amount")) or 0.0
                try:
                    tno = int(r.get("Transact. No.") or 0)
                except (TypeError, ValueError):
                    tno = 0
                a = agg.get(sym)
                if a is None:
                    # [low, high, qty, amt, first_no, first_rate,
                    #  last_no, last_rate]
                    agg[sym] = [rate, rate, qty, amt,
                                tno, rate, tno, rate]
                    order.append(sym)
                else:
                    a[0] = min(a[0], rate)   # low
                    a[1] = max(a[1], rate)   # high
                    a[2] += qty
                    a[3] += amt
                    # File order is NOT trade order; first/last must be
                    # selected by Transact. No. sequence.
                    if tno and (a[4] == 0 or tno < a[4]):
                        a[4], a[5] = tno, rate
                    if tno and (a[6] == 0 or tno > a[6]):
                        a[6], a[7] = tno, rate
        for sym in order:
            a = agg[sym]
            yield sym, day, a[5], a[1], a[0], a[7], int(a[2]), a[3]


def load_ohlcv(path, vol_key, amt_key=None):
    """Return {(symbol,date): (o,h,l,c,vol,amt)}."""
    out = {}
    if not path.exists():
        return out
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            sym = (r.get("symbol") or "").strip().upper()
            d = (r.get("trade_date") or r.get("date") or "")[:10]
            co, ch, cl, cc = (_f(r.get("open")), _f(r.get("high")),
                              _f(r.get("low")), _f(r.get("close")))
            if not sym or not d or co is None or ch is None or cl is None or cc is None:
                continue
            out[(sym, d)] = (co, ch, cl, cc, _f(r.get(vol_key)) or 0.0,
                             _f(r.get(amt_key)) if amt_key else None)
    return out


def main():
    zeuton = load_ohlcv(ZEUTON_CSV, "volume")
    chukul = load_ohlcv(CHUKUL_CSV, "volume")
    print(f"loaded zeuton={len(zeuton)} chukul={len(chukul)}", file=sys.stderr)

    stats = defaultdict(lambda: {"keys": 0, "hlc_exact": 0, "hlc_tol": 0,
                                 "close_only": 0, "vol_match": 0,
                                 "mismatch": 0, "no_bar": 0})
    n_rows = 0
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "date", "src", "fs_h", "fs_l", "fs_c",
                    "fs_vol", "bar_h", "bar_l", "bar_c", "bar_vol",
                    "hlc_match", "close_match", "vol_match"])
        for sym, day, fo, fh, fl, fc, fv, fa in floorsheet_ohlcv():
            n_rows += 1
            if n_rows % 200 == 0:
                print(f"  {n_rows} sessions*symbols...", file=sys.stderr)
            for src, bars in (("zeuton", zeuton), ("chukul", chukul)):
                bar = bars.get((sym, day))
                st = stats[src]
                st["keys"] += 1
                if bar is None:
                    st["no_bar"] += 1
                    continue
                bo, bh, bl, bc, bv, _ = bar
                hlc_ok = (abs(bh - fh) <= TOL and abs(bl - fl) <= TOL
                          and abs(bc - fc) <= TOL)
                close_ok = abs(bc - fc) <= TOL
                vol_ok = bv is not None and abs(bv - fv) <= max(1.0, fv * 0.001)
                if hlc_ok:
                    st["hlc_exact"] += 1
                    if vol_ok:
                        st["vol_match"] += 1
                elif close_ok:
                    st["close_only"] += 1
                else:
                    st["mismatch"] += 1
                    w.writerow([sym, day, src, fh, fl, fc, fv, bh, bl, bc, bv,
                                int(hlc_ok), int(close_ok), int(vol_ok)])
    result = {
        "generated_at": "2026-11-29",
        "floorsheet_dir": str(FS_DIR),
        "tolerance": TOL,
        "floorsheet_symbol_sessions": n_rows,
        "sources": {k: dict(v) for k, v in stats.items()},
        "note": ("floorsheet first/last selected by Transact. No.; "
                 "H/L/C equivalent = min/max/last-by-transact rate. "
                 "zeuton/chukul bars keyed "
                 "on trade_date."),
    }
    OUT_JSON.write_text(json.dumps(result, indent=2))
    print(json.dumps(result["sources"], indent=2))


if __name__ == "__main__":
    main()
