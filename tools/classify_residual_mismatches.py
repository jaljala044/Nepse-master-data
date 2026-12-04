"""Classify residual kaggle-floorsheet vs archive OHLCV mismatches (Z5).

For each row in evidence/kaggle_floorsheet_ohlcv_reconciliation_*.csv
(hlc_match=0), re-derive the archive bar including zeuton's ADJUSTED
OHLC columns and classify:

  RANGE_MATCH_CLOSE_BASIS   fs min/max == bar min/max, only close differs
                            (floorsheet close = last-trade-by-transact-no;
                            archive close may be official/settlement close)
  ADJUSTED_BASIS_MATCH       raw bar mismatches but zeuton adj_* matches fs
  VOLUME_ONLY                prices match within tol but volume differs
  GENUINE_CONFLICT           no field-level agreement -> conflict ledger

Review-only; admitted=0.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

RECON_CSV = Path("evidence/kaggle_floorsheet_ohlcv_reconciliation_2026-11-29.csv")
ZEUTON_CSV = Path("data/staging/zeuton/nepse_prices.csv")
CHUKUL_CSV = Path("evidence/admission_source_chukul_2026-11-29.csv")
OUT_JSON = Path("evidence/kaggle_residual_mismatch_classification_2026-11-29.json")
OUT_CSV = Path("evidence/kaggle_residual_mismatch_classification_2026-11-29.csv")
TOL = 0.011


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def close(a, b):
    return a is not None and b is not None and abs(a - b) <= TOL


def main():
    # mismatch keys per source
    mism = defaultdict(list)
    with open(RECON_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            mism[r["src"]].append(r)

    # zeuton lookup incl. adjusted columns (only needed for zeuton mismatches)
    zkeys = {(r["symbol"], r["date"]) for r in mism.get("zeuton", [])}
    zeuton = {}
    with open(ZEUTON_CSV, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            k = (r["symbol"].strip().upper(), r["date"][:10])
            if k not in zkeys:
                continue
            zeuton[k] = tuple(_f(r[c]) for c in
                              ("open", "high", "low", "close",
                               "adj_open", "adj_high", "adj_low", "adj_close",
                               "volume")) + (bool(r.get("adjustments")),)

    ckeys = {(r["symbol"], r["date"]) for r in mism.get("chukul", [])}
    chukul = {}
    with open(CHUKUL_CSV, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            k = (r["symbol"].strip().upper(), (r.get("trade_date") or "")[:10])
            if k not in ckeys:
                continue
            chukul[k] = tuple(_f(r[c]) for c in
                              ("open", "high", "low", "close", "volume"))

    verdict = Counter()
    sym_verdict = defaultdict(Counter)
    n = 0
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["symbol", "date", "src", "verdict", "fs_h", "fs_l", "fs_c",
                    "bar_h", "bar_l", "bar_c", "adj_h", "adj_l", "adj_c",
                    "vol_match"])
        for src, rows in mism.items():
            for r in rows:
                n += 1
                sym, day = r["symbol"], r["date"]
                fh, fl, fc = _f(r["fs_h"]), _f(r["fs_l"]), _f(r["fs_c"])
                bh, bl, bc = _f(r["bar_h"]), _f(r["bar_l"]), _f(r["bar_c"])
                bv, vm = _f(r["bar_vol"]), r["vol_match"] == "1"
                adj_h = adj_l = adj_c = None
                has_adj = False

                if src == "zeuton":
                    bar = zeuton.get((sym, day))
                    if bar:
                        (bo, bh2, bl2, bc2, ao, ah, al, ac, zv, has_adj) = bar
                        bh, bl, bc = bh2, bl2, bc2
                        adj_h, adj_l, adj_c = ah, al, ac
                else:
                    bar = chukul.get((sym, day))
                    if bar:
                        _, bh2, bl2, bc2, zv = bar
                        bh, bl, bc = bh2, bl2, bc2

                rng = close(bh, fh) and close(bl, fl)
                full = rng and close(bc, fc)
                adj_full = (has_adj and close(adj_h, fh) and close(adj_l, fl)
                            and close(adj_c, fc))
                adj_rng = (has_adj and close(adj_h, fh) and close(adj_l, fl))

                if full:
                    v = "CLOSE_ONLY_DIFF"  # shouldn't happen (hlc_match=0)
                elif rng:
                    v = "RANGE_MATCH_CLOSE_BASIS"
                elif adj_full:
                    v = "ADJUSTED_BASIS_MATCH"
                elif adj_rng:
                    v = "ADJUSTED_RANGE_MATCH_CLOSE_BASIS"
                elif vm:
                    v = "VOLUME_ONLY"
                else:
                    v = "GENUINE_CONFLICT"
                verdict[(src, v)] += 1
                sym_verdict[sym][v] += 1
                w.writerow([sym, day, src, v, fh, fl, fc, bh, bl, bc,
                            adj_h, adj_l, adj_c, int(vm)])

    result = {
        "generated_at": "2026-11-29",
        "inputs": {"recon_csv": str(RECON_CSV),
                   "zeuton": str(ZEUTON_CSV), "chukul": str(CHUKUL_CSV)},
        "tolerance": TOL,
        "mismatch_rows": n,
        "verdicts": {f"{s}|{v}": c for (s, v), c in sorted(verdict.items())},
        "top_conflict_symbols": {
            s: dict(c) for s, c in
            sorted(sym_verdict.items(),
                   key=lambda kv: -kv[1].get("GENUINE_CONFLICT", 0))[:20]
            if c.get("GENUINE_CONFLICT")},
        "note": ("floorsheet close = last-trade rate by Transact. No.; "
                 "archive close may be official/settlement price -> "
                 "RANGE_MATCH_CLOSE_BASIS is expected, not an error."),
    }
    OUT_JSON.write_text(json.dumps(result, indent=2))
    print(json.dumps(result["verdicts"], indent=2))
    print("rows:", n)


if __name__ == "__main__":
    main()
