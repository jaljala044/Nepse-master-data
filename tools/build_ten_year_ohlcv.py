"""Build a 10-year OHLCV dataset (2016-01-01 -> 2026-11-27).

Primary spine: staged Chukul unadjusted OHLCV+amount (NPT dates).
Fill/corroboration: srijan daily CSVs, then zeuton unadjusted.
Adjusted basis: zeuton adj_open/high/low/close + adjustments where present.

Output (gitignored bulk staging):
  data/staging/ten_year_ohlcv/ten_year_YYYY.csv
Manifest: reports/ten_year_ohlcv_manifest.json
All rows UNVERIFIED_SOURCE_ONLY; no admission effect.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START, END = "2016-01-01", "2026-11-27"
CHUKUL = ROOT / "data/staging/chukul_ohlcv_2015_2026"
SRIJAN = ROOT / "data/staging/srijan_nepse_data/daily"
ZEUTON = ROOT / "data/staging/zeuton/nepse_prices.csv"
OUT = ROOT / "data/staging/ten_year_ohlcv"
MANIFEST = ROOT / "reports/ten_year_ohlcv_manifest.json"

HEADER = ["symbol", "trade_date", "open", "high", "low", "close",
          "volume", "turnover", "price_basis", "adj_open", "adj_high",
          "adj_low", "adj_close", "adjustment_factor",
          "primary_source", "fill_source", "verification_status"]


def num(v):
    try:
        if v in (None, ""):
            return ""
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return ""


def in_range(d):
    return START <= d <= END


def load_chukul():
    out = {}
    for y in range(2016, 2027):
        p = CHUKUL / f"chukul_ohlcv_{y}.csv"
        if not p.exists():
            continue
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                d = r["trade_date"]
                if in_range(d):
                    out[(r["symbol"], d)] = (
                        num(r["open"]), num(r["high"]), num(r["low"]),
                        num(r["close"]), num(r["volume"]), num(r["amount"]),
                        "chukul_unadjusted")
    return out


def load_srijan():
    out = {}
    for p in sorted(SRIJAN.glob("*/*.csv")):
        with open(p, newline="", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "")[:10]
                sym = (r.get("symbol") or "").strip().upper()
                if sym and in_range(d):
                    out[(sym, d)] = (
                        num(r.get("open")), num(r.get("high")),
                        num(r.get("low")), num(r.get("close")),
                        num(r.get("volume")), num(r.get("turnover")),
                        "srijan_unadjusted")
    return out


def load_zeuton():
    unadj, adj = {}, {}
    with open(ZEUTON, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "")[:10]
            sym = (r.get("symbol") or "").strip().upper()
            if not sym or not in_range(d):
                continue
            key = (sym, d)
            unadj[key] = (num(r.get("open")), num(r.get("high")),
                          num(r.get("low")), num(r.get("close")),
                          num(r.get("volume")), num(r.get("turnover")),
                          "zeuton_unadjusted")
            adj[key] = (num(r.get("adj_open")), num(r.get("adj_high")),
                        num(r.get("adj_low")), num(r.get("adj_close")),
                        (r.get("adjustments") or "").strip())
    return unadj, adj


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    chuk = load_chukul()
    srj = load_srijan()
    zeu_un, zeu_adj = load_zeuton()

    primary = dict(chuk)
    fill = {}
    for k, v in srj.items():
        if k not in primary:
            fill[k] = v
    for k, v in zeu_un.items():
        if k not in primary and k not in fill:
            fill[k] = v
    primary.update(fill)

    rows_by_year = defaultdict(list)
    n_adj = 0
    for (sym, d), v in primary.items():
        o, h, l, c, vol, to, src = v
        a = zeu_adj.get((sym, d))
        if a and any(x != "" for x in a[:4]):
            n_adj += 1
            ao, ah, al, ac, factor = a
        else:
            ao = ah = al = ac = factor = ""
        src_primary = src if (sym, d) in chuk else (
            "srijan_unadjusted" if (sym, d) in srj and (sym, d) not in chuk else "zeuton_unadjusted")
        rows_by_year[d[:4]].append([
            sym, d, o, h, l, c, vol, to, "unadjusted",
            ao, ah, al, ac, factor, src_primary,
            "" if (sym, d) in chuk else src,
            "UNVERIFIED_SOURCE_ONLY"])

    counts = {}
    for y, rows in sorted(rows_by_year.items()):
        rows.sort(key=lambda r: (r[0], r[1]))
        p = OUT / f"ten_year_{y}.csv"
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            w.writerows(rows)
        counts[y] = len(rows)

    manifest = {
        "generated_at": "2026-11-29", "start_date": START, "end_date": END,
        "output_dir": str(OUT),
        "chukul_rows": len(chuk), "srijan_rows": len(srj),
        "zeuton_rows": len(zeu_un), "merged_rows": len(primary),
        "fill_rows": len(fill), "adjusted_covered_rows": n_adj,
        "year_partitions": counts,
        "note": ("primary=chukul unadjusted, fill=srijan then zeuton; "
                 "adjusted OHLC from zeuton adj_* where available; "
                 "all UNVERIFIED_SOURCE_ONLY"),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(json.dumps({k: manifest[k] for k in
                      ("merged_rows", "fill_rows", "adjusted_covered_rows")},
                     indent=2))


if __name__ == "__main__":
    main()
