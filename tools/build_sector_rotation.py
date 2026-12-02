"""P9.7 — sector rotation metrics from verified/sector/sector_history.csv.

Per sector index: weekly and monthly total return, rank among sectors,
and vs NEPSE Index. Rotation signal = rank delta vs prior period.
Review-only; hf_indices provenance.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window, EXCLUDED_LABEL

SRC = Path("verified/sector/sector_history.csv")
W_OUT = Path("verified/sector/sector_rotation_weekly.csv")
M_OUT = Path("verified/sector/sector_rotation_monthly.csv")
REP = Path("reports/sector_rotation_summary.json")


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def period_key(d, kind):
    y, m, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
    if kind == "W":
        # ISO week
        import datetime as dt
        iso = dt.date(y, m, dd).isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    return f"{y}-{m:02d}"


def build(kind):
    # per sector: period -> (first_close, last_close)
    per = defaultdict(dict)
    sectors = set()
    with open(SRC, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sec = r["sector"]
            d = r["date"][:10]
            if record_in_window(d):
                continue
            c = _f(r.get("close"))
            if c is None:
                continue
            sectors.add(sec)
            pk = period_key(d, kind)
            slot = per[sec].setdefault(pk, [None, None])
            if slot[0] is None:
                slot[0] = c
            slot[1] = c
    # returns per period per sector
    periods = sorted({pk for sec in per for pk in per[sec]})
    rets = defaultdict(dict)  # period -> sector -> ret%
    for sec, dct in per.items():
        for pk, (o, c) in dct.items():
            if o:
                rets[pk][sec] = round(100.0 * (c - o) / o, 3)
    # ranks
    rows = []
    for pk in periods:
        ranked = sorted(rets[pk].items(), key=lambda kv: -kv[1])
        for rank, (sec, ret) in enumerate(ranked, 1):
            rows.append([pk, sec, ret, rank, len(ranked)])
    # rank delta vs prior period
    prev_rank = {}
    out_rows = []
    for pk in periods:
        cur = {sec: rank for pk2, sec, ret, rank, _ in rows if pk2 == pk}
        for pk2, sec, ret, rank, tot in rows:
            if pk2 != pk:
                continue
            delta = ""
            if sec in prev_rank:
                delta = prev_rank[sec] - rank  # positive = improved rank
            out_rows.append([pk, sec, ret, rank, tot, delta])
        prev_rank = cur
    out = W_OUT if kind == "W" else M_OUT
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["period", "sector", "period_return_pct", "rank",
                    "sector_count", "rank_delta_vs_prior"])
        w.writerows(out_rows)
    return len(periods), len(out_rows)


def main():
    nw, rw = build("W")
    nm, rm = build("M")
    REP.write_text(json.dumps({
        "generated_at": "2026-11-29",
        "source": str(SRC),
        "weekly_periods": nw, "weekly_rows": rw,
        "monthly_periods": nm, "monthly_rows": rm,
        "outputs": [str(W_OUT), str(M_OUT)],
        "note": "rank_delta_vs_prior positive = sector improved rank",
    }, indent=2))
    print(f"weekly {nw} periods/{rw} rows; monthly {nm}/{rm}")


if __name__ == "__main__":
    main()
