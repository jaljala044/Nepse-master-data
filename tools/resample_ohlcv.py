"""Resample partitioned daily OHLCV into weekly and monthly views (P8.5).

Reads verified/ohlcv/daily/*.csv and partially_verified/ohlcv/*.csv.
Groups by (security_id, symbol, price_basis, candidate_set) so each
source lineage stays separate — no cross-source mixing or double
counting. Week = ISO year-week (Mon-start); month = YYYY-MM.

OHLCV rules: open = first session open, high = max, low = min,
close = last session close, volume = sum. Input files are year-
partitioned and rows are date-ordered, so first/last seen per period
are correct. Rows failing OHLC geometry are counted and skipped.
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window, EXCLUDED_LABEL

ROOT = Path(__file__).resolve().parent.parent
IN_GLOBS = [("verified/ohlcv/daily", "verified/ohlcv/weekly",
             "verified/ohlcv/monthly", "ohlcv_weekly.csv",
             "ohlcv_monthly.csv"),
            ("partially_verified/ohlcv", "partially_verified/ohlcv_weekly",
             "partially_verified/ohlcv_monthly", "ohlcv_weekly.csv",
             "ohlcv_monthly.csv")]


def iso_week(d):
    y, w, _ = date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def valid(o, h, l, c):
    try:
        o, h, l, c = float(o), float(h), float(l), float(c)
    except (TypeError, ValueError):
        return None
    if min(o, h, l, c) <= 0 or h < l or h < o or h < c or l > o or l > c:
        return None
    return o, h, l, c


def run(root):
    root = Path(root)
    totals = {}
    for src_dir, wk_dir, mo_dir, wk_name, mo_name in IN_GLOBS:
        src = root / src_dir
        if not src.is_dir():
            continue
        wk_acc = {}
        mo_acc = {}
        skipped = rows = excluded = 0
        for p in sorted(src.glob("*.csv")):
            with p.open(newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    rows += 1
                    d = r["trade_date"]
                    if record_in_window(d):
                        excluded += 1
                        continue
                    key = (r["security_id"], r["symbol"], r["price_basis"],
                           r["candidate_set"])
                    v = valid(r["open"], r["high"], r["low"], r["close"])
                    if v is None:
                        skipped += 1
                        continue
                    o, h, l, c = v
                    try:
                        vol = float(r["volume"] or 0)
                    except (TypeError, ValueError):
                        vol = 0.0
                    for acc, per in ((wk_acc, iso_week(d)), (mo_acc, d[:7])):
                        k = key + (per,)
                        a = acc.get(k)
                        if a is None:
                            acc[k] = [o, h, l, c, vol, 1]
                        else:
                            a[1] = max(a[1], h)
                            a[2] = min(a[2], l)
                            a[3] = c
                            a[4] += vol
                            a[5] += 1
        counts_w = _write(root / wk_dir / wk_name, wk_acc)
        counts_m = _write(root / mo_dir / mo_name, mo_acc)
        totals[src_dir] = {"rows_in": rows,
                           "invalid_ohlc_skipped": skipped,
                           "excluded_pre_2015": excluded,
                           "excluded_label": EXCLUDED_LABEL,
                           "weekly_rows": counts_w, "monthly_rows": counts_m}
    (root / "reports/resample_summary.json").write_text(
        json.dumps({"kind": "ohlcv_resample", "totals": totals,
                    "admitted_records": 0}, indent=2) + "\n")
    return totals


def _write(path, acc):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["security_id", "symbol", "price_basis", "candidate_set",
                    "period", "open", "high", "low", "close", "volume",
                    "session_count", "verification_status"])
        for (sid, sym, basis, cs, per), a in sorted(acc.items()):
            o, h, l, c, vol, n = a
            w.writerow([sid, sym, basis, cs, per, o, h, l, c, vol, n,
                        "RESAMPLED_FROM_DAILY"])
    return len(acc)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    print(json.dumps(run(a.root), indent=2))


if __name__ == "__main__":
    main()
