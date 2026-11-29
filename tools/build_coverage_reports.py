"""Build OHLCV coverage reports across all staged sources (spec §11).

Emits reports/coverage_by_symbol.csv, coverage_by_date.csv and
coverage_by_year.csv. Read-only over source files; counts symbol-date
presence per source — no record content is altered.

Sources: zeuton, chukul, sharesansar, smc-data OHLCV CSVs,
official today-price capture. Date column semantics differ per source
(chukul bar ts -> NPT date handled by caller-provided convention:
naive-UTC date of epoch seconds is the trading date per the verified
18:15-UTC = next-day-00:00-NPT finding is NOT applied here — chukul `t`
is already the bar's own timestamp and prior work established
trading_date = UTC date of t; see docs for the NPT+1d correction used
in joins).
"""
import argparse
import csv
import gzip
import io
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCANNER = ROOT.parent / "nepse-elite-ai-scanner-pro"


def add(rows, source, sym, date):
    if sym and date:
        rows[source].add((sym, date))


def load_zeuton(root, rows):
    p = root / "data/staging/zeuton/nepse_prices.csv"
    if not p.is_file():
        return 0
    n = 0
    with p.open() as f:
        for r in csv.DictReader(f):
            add(rows, "zeuton", r["symbol"], r["date"])
            n += 1
    return n


def load_chukul(root, rows):
    n = 0
    for base in (root / "data/staging/chukul_historydata",
                 SCANNER / "data/evidence/raw/chukul/historydata/2026-11-29/symbols"):
        if not base.is_dir():
            continue
        for p in base.glob("*.json"):
            try:
                doc = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            sym = p.stem
            for ts in doc.get("t", []):
                d = datetime.fromtimestamp(float(ts), tz=timezone.utc).date().isoformat()
                add(rows, "chukul", sym, d)
                n += 1
    return n


def load_sharesansar(root, rows):
    n = 0
    for p in (root / "data/staging/sharesansar_history").glob("*.json"):
        try:
            doc = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        sym = doc.get("symbol") or p.stem
        for r in doc.get("rows", []):
            add(rows, "sharesansar", sym, r[0])
            n += 1
    return n


def load_smc(root, rows):
    n = 0
    smc = ROOT.parent / "nepse-smc-data" / "03_stock_charts_ohlcv"
    for p in smc.glob("*_OHLCV.csv"):
        sym = p.name[:-len("_OHLCV.csv")]
        try:
            with p.open(newline="") as f:
                r = csv.reader(f)
                next(r, None)
                for row in r:
                    if row and row[0]:
                        add(rows, "smc_ohlcv", sym, row[0])
                        n += 1
        except (OSError, csv.Error):
            continue
    return n


def load_official(root, rows):
    n = 0
    pv = SCANNER / "data/evidence/raw/nepse/price-volume-history"
    for rep in pv.glob("*/*-response-body.bin"):
        day = rep.name[:10]
        try:
            doc = json.loads(rep.read_text())
        except (OSError, ValueError):
            continue
        for r in doc.get("content", []):
            add(rows, "nepse_official", r.get("symbol"), day)
            n += 1
    return n


def run(root, outdir):
    root = Path(root)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rows = defaultdict(set)
    counts = {
        "zeuton": load_zeuton(root, rows),
        "chukul": load_chukul(root, rows),
        "sharesansar": load_sharesansar(root, rows),
        "smc_ohlcv": load_smc(root, rows),
        "nepse_official": load_official(root, rows),
    }

    sym_stats = defaultdict(lambda: defaultdict(int))
    sym_dates = defaultdict(lambda: ["9999", ""])
    date_stats = defaultdict(lambda: defaultdict(int))
    year_stats = defaultdict(lambda: defaultdict(int))
    for src, keys in rows.items():
        for sym, d in keys:
            sym_stats[sym][src] += 1
            sym_stats[sym]["total"] += 1
            sd = sym_dates[sym]
            if d < sd[0]:
                sd[0] = d
            if d > sd[1]:
                sd[1] = d
            date_stats[d][src] += 1
            date_stats[d]["total"] += 1
            year_stats[d[:4]][src] += 1
            year_stats[d[:4]]["total"] += 1

    sources = ["zeuton", "chukul", "sharesansar", "smc_ohlcv", "nepse_official"]
    with (outdir / "coverage_by_symbol.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol"] + sources + ["total_symbol_days", "first_date", "last_date"])
        for sym in sorted(sym_stats):
            st = sym_stats[sym]
            first, last = sym_dates[sym]
            w.writerow([sym] + [st.get(s, 0) for s in sources]
                       + [st["total"], first if first != "9999" else "",
                          last])
    with (outdir / "coverage_by_date.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date"] + sources + ["total_symbols"])
        for d in sorted(date_stats):
            st = date_stats[d]
            w.writerow([d] + [st.get(s, 0) for s in sources] + [st["total"]])
    with (outdir / "coverage_by_year.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year"] + sources + ["total_symbol_days"])
        for y in sorted(year_stats):
            st = year_stats[y]
            w.writerow([y] + [st.get(s, 0) for s in sources] + [st["total"]])

    all_keys = set().union(*rows.values()) if rows else set()
    summary = {"kind": "ohlcv_coverage", "sources_rows": counts,
               "unique_symbol_date_keys": len(all_keys),
               "symbols": len(sym_stats), "dates": len(date_stats),
               "outputs": ["coverage_by_symbol.csv", "coverage_by_date.csv",
                           "coverage_by_year.csv"]}
    (outdir / "coverage_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--outdir", type=Path, default=ROOT / "reports")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.outdir), indent=2))


if __name__ == "__main__":
    main()
