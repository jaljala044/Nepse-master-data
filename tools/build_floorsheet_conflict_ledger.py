"""Emit floorsheet-vs-archive conflict ledger from Z5 classification.

Filters evidence/kaggle_residual_mismatch_classification_2026-11-29.csv
to GENUINE_CONFLICT rows and writes a P7.10-style quarantine/resolution
ledger. Review-only; admitted=0; status=OPEN pending arbitration.
"""
import csv
import json
from collections import Counter
from pathlib import Path

SRC = Path("evidence/kaggle_residual_mismatch_classification_2026-11-29.csv")
OUT_CSV = Path("evidence/floorsheet_archive_conflict_ledger_2026-11-29.csv")
OUT_JSON = Path("evidence/floorsheet_archive_conflict_ledger_2026-11-29.json")


def main():
    n = 0
    per_src = Counter()
    per_sym = Counter()
    dates = set()
    with open(SRC, newline="", encoding="utf-8") as f, \
            open(OUT_CSV, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow([
            "symbol", "trade_date", "conflict_source",
            "floorsheet_high", "floorsheet_low", "floorsheet_close_proxy",
            "archive_high", "archive_low", "archive_close",
            "archive_adj_high", "archive_adj_low", "archive_adj_close",
            "volume_match", "classification", "status",
        ])
        for r in csv.DictReader(f):
            if r["verdict"] != "GENUINE_CONFLICT":
                continue
            n += 1
            per_src[r["src"]] += 1
            per_sym[r["symbol"]] += 1
            dates.add(r["date"])
            w.writerow([
                r["symbol"], r["date"], r["src"],
                r["fs_h"], r["fs_l"], r["fs_c"],
                r["bar_h"], r["bar_l"], r["bar_c"],
                r["adj_h"], r["adj_l"], r["adj_c"],
                r["vol_match"],
                "FLOORSHEET_VS_ARCHIVE_OHLC_CONFLICT",
                "OPEN",
            ])
    result = {
        "generated_at": "2026-11-29",
        "source_classification_csv": str(SRC),
        "conflict_rows": n,
        "by_source": dict(per_src),
        "unique_symbols": len(per_sym),
        "unique_dates": len(dates),
        "date_range": [min(dates), max(dates)] if dates else None,
        "top_symbols": per_sym.most_common(20),
        "status": "OPEN_PENDING_ARBITRATION",
        "note": ("floorsheet close = last-trade rate by Transact. No.; "
                 "archive close may be official/settlement -> close diffs "
                 "alone were excluded upstream; these rows disagree on "
                 "high/low or worse."),
    }
    OUT_JSON.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: result[k] for k in
                      ("conflict_rows", "by_source", "unique_symbols",
                       "unique_dates", "date_range")}, indent=2))
    print("top:", result["top_symbols"][:10])


if __name__ == "__main__":
    main()
