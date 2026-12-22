"""P8.6 — stock-wise OHLCV view: per-symbol consolidated CSVs.

Reads all year partitions under verified/ohlcv/daily/ and writes
verified/ohlcv/by_symbol/<SYMBOL>.csv sorted by trade_date, preserving
the master schema. Regenerable working-tree artifact (verified/ohlcv/
is gitignored bulk output). Date-wise view is served by
reports/coverage_by_date.csv + year partitions; yearly view = the
partitions themselves.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_GLOB = "verified/ohlcv/daily/ohlcv_verified_*.csv"
OUT_DIR = ROOT / "verified/ohlcv/by_symbol"
REPORT = ROOT / "reports/symbol_views_summary.json"


def main():
    rows = defaultdict(list)
    header = None
    for p in sorted(ROOT.glob(SRC_GLOB)):
        with open(p, newline="", encoding="utf-8") as f:
            rd = csv.reader(f)
            h = next(rd)
            if header is None:
                header = h
            for r in rd:
                rows[r[1]].append(r)  # symbol is col 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    for sym, rs in rows.items():
        rs.sort(key=lambda r: r[2])  # trade_date col 2
        with open(OUT_DIR / f"{sym}.csv", "w", newline="",
                  encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rs)
        counts[sym] = len(rs)
    REPORT.write_text(json.dumps({
        "generated_at": "2026-11-29",
        "symbols": len(counts),
        "total_rows": sum(counts.values()),
        "output_dir": str(OUT_DIR),
        "note": ("stock-wise view of verified OHLCV; date-wise = "
                 "reports/coverage_by_date.csv; yearly = "
                 "ohlcv_verified_YYYY.csv partitions"),
    }, indent=2))
    print("symbols:", len(counts), "rows:", sum(counts.values()))


if __name__ == "__main__":
    main()
