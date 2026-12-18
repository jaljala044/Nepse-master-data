"""P9.6 — bulk transaction extraction from kaggle floorsheet archive.

Scans data/staging/kaggle_floorsheet/NEPSE_data/*/*_floorsheet.csv and
emits contracts whose Amount >= BULK_AMOUNT_THRESHOLD (default
10,000,000 NPR ~ USD 75k) as bulk candidates, plus a per-day summary.

Review-only; these are transaction-level candidates, not exchange-
declared "bulk deals" (NEPSE has no formal bulk-deal tape in this
archive). Threshold is a project convention, documented in output.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

FS_DIR = Path("data/staging/kaggle_floorsheet/NEPSE_data")
OUT_CSV = Path("verified/floorsheet/bulk_transactions.csv")
OUT_JSON = Path("reports/bulk_transactions_summary.json")
THRESHOLD = 10_000_000.0


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main():
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    n_files = n_rows = n_bulk = 0
    per_day = defaultdict(lambda: [0, 0.0])
    per_sym = defaultdict(int)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["trade_date", "transact_no", "symbol", "buyer",
                    "seller", "quantity", "rate", "amount",
                    "classification", "verification_status"])
        for path in sorted(FS_DIR.glob("*/*_floorsheet.csv")):
            day = path.name[:4] + "-" + path.name[5:7] + "-" + path.name[8:10]
            n_files += 1
            try:
                f = open(path, newline="", encoding="utf-8-sig",
                         errors="replace")
            except OSError:
                continue
            with f:
                for r in csv.DictReader(f):
                    n_rows += 1
                    amt = _f(r.get("Amount"))
                    if amt is None or amt < THRESHOLD:
                        continue
                    n_bulk += 1
                    sym = (r.get("Symbol") or "").strip().upper()
                    per_day[day][0] += 1
                    per_day[day][1] += amt
                    per_sym[sym] += 1
                    w.writerow([day, r.get("Transact. No."), sym,
                                r.get("Buyer"), r.get("Seller"),
                                r.get("Quantity"), r.get("Rate"), amt,
                                "BULK_CANDIDATE_AMOUNT_GE_10M",
                                "UNVERIFIED_SOURCE_ONLY"])
            if n_files % 400 == 0:
                print(f"  {n_files} files, {n_bulk} bulk rows",
                      file=sys.stderr, flush=True)
    result = {
        "generated_at": "2026-11-29",
        "source_dir": str(FS_DIR),
        "files_scanned": n_files,
        "transactions_scanned": n_rows,
        "bulk_candidates": n_bulk,
        "amount_threshold_npr": THRESHOLD,
        "unique_dates_with_bulk": len(per_day),
        "unique_symbols": len(per_sym),
        "top_symbols": sorted(per_sym.items(), key=lambda kv: -kv[1])[:20],
        "output": str(OUT_CSV),
        "note": ("amount-threshold candidates, not exchange-declared "
                 "bulk deals; kaggle floorsheet provenance"),
    }
    OUT_JSON.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: result[k] for k in
                      ("files_scanned", "transactions_scanned",
                       "bulk_candidates", "unique_dates_with_bulk")},
                     indent=2))


if __name__ == "__main__":
    main()
