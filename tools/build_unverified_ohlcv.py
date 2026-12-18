"""P8.3 — populate unverified/ OHLCV partition from aabishkar2 + menace.

Converts the two unverified single/dual-source cohorts into the master
OHLCV schema and writes year-partitioned CSVs under
unverified/ohlcv/daily/. All rows tier=UNVERIFIED,
verification_status=UNVERIFIED_SOURCE_ONLY — these sources never
entered the admission candidate set.

Sources:
  data/staging/aabishkar2/<SYM>.csv  — published_date,open,high,low,
      close,per_change,traded_quantity,traded_amount,status (74 files)
  data/staging/menace/<SYM>_unadjusted.csv — time,symbol,open,close,
      high,low,volume,category (77 files, all-unadjusted basis)

Cross-source dedup: menace is processed first so its all-unadjusted
basis wins on shared (symbol, trade_date) keys; aabishkar2 only fills
keys menace does not cover. Within-partition (symbol, trade_date) keys
must be unique.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window, EXCLUDED_LABEL

ROOT = Path(__file__).resolve().parent.parent
AAB = ROOT / "data/staging/aabishkar2"
MEN = ROOT / "data/staging/menace"
OUT_DIR = ROOT / "unverified/ohlcv/daily"
REPORT = ROOT / "reports/unverified_ohlcv_summary.json"

HEADER = ["security_id", "symbol", "trade_date", "open", "high", "low",
          "close", "volume", "price_basis", "candidate_set", "source_id",
          "provenance_ref", "tier", "reasons", "ato_classification",
          "verification_status"]


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def emit(rows_by_year):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    counts = {}
    for year, rows in rows_by_year.items():
        p = OUT_DIR / f"ohlcv_unverified_{year}.csv"
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            w.writerows(rows)
        counts[year] = len(rows)
    return counts


def main():
    rows_by_year = defaultdict(list)
    n_aab = n_men = n_excluded = 0
    seen = set()  # (symbol, trade_date) cross-source dedup; menace first

    for p in sorted(MEN.glob("*.csv")):
        with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                sym = (r.get("symbol") or p.stem.replace("_unadjusted", "")
                       ).strip().upper()
                d = (r.get("time") or "")[:10]
                o, h, l, c = (_f(r.get("open")), _f(r.get("high")),
                              _f(r.get("low")), _f(r.get("close")))
                if not d or not sym or None in (o, h, l, c):
                    continue
                if record_in_window(d):
                    n_excluded += 1
                    continue
                k = (sym, d)
                if k in seen:
                    continue
                seen.add(k)
                n_men += 1
                rows_by_year[d[:4]].append([
                    "", sym, d, o, h, l, c,
                    int(_f(r.get("volume")) or 0),
                    "unadjusted", "menace", "menace",
                    p.name, "UNVERIFIED",
                    "unverified_source_only", "", "UNVERIFIED_SOURCE_ONLY"])

    for p in sorted(AAB.glob("*.csv")):
        sym = p.stem.upper()
        with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                d = (r.get("published_date") or "")[:10]
                o, h, l, c = (_f(r.get("open")), _f(r.get("high")),
                              _f(r.get("low")), _f(r.get("close")))
                if not d or None in (o, h, l, c):
                    continue
                if record_in_window(d):
                    n_excluded += 1
                    continue
                k = (sym, d)
                if k in seen:
                    continue
                seen.add(k)
                n_aab += 1
                rows_by_year[d[:4]].append([
                    "", sym, d, o, h, l, c,
                    int(_f(r.get("traded_quantity")) or 0),
                    "raw", "aabishkar2", "aabishkar2",
                    p.name, "UNVERIFIED",
                    "unverified_source_only", "", "UNVERIFIED_SOURCE_ONLY"])

    counts = emit(rows_by_year)
    result = {
        "generated_at": "2026-11-29",
        "aabishkar2_rows": n_aab,
        "menace_rows": n_men,
        "excluded_pre_2015": n_excluded,
        "excluded_label": EXCLUDED_LABEL,
        "total_rows": n_aab + n_men,
        "year_partitions": counts,
        "output_dir": str(OUT_DIR),
        "note": ("UNVERIFIED cohort — never in admission candidate set; "
                 "cross-source dedup prefers menace all-unadjusted basis; "
                 "aabishkar2 published_date assumed = trade_date."),
    }
    REPORT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2)[:1500])


if __name__ == "__main__":
    main()
