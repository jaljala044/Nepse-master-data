"""Validate 2015-01-01+ Chukul/ShareSansar OHLCV extracts.

Emits review-only evidence under
evidence/source_ohlcv_2015_validation_2026-11-29/:

  per_symbol_gap_ledger.csv      — per source+symbol coverage vs calendar
  geometry_violation_classification.csv — OHLC geometry issues typed
  session_adjudication_candidates.csv    — market dates with zero bars / extra bars
  validation_summary.json

Gap logic: expected sessions = calendar VERIFIED/open dates between the
symbol's first observed bar and 2026-11-27. This avoids penalising
pre-listing history; long zero-bar runs are still flagged for review
(suspension vs missing). No admission effect.
"""
import csv
import json
import bisect
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START = "2015-01-01"
END = "2026-11-27"
OUT = ROOT / "evidence/source_ohlcv_2015_validation_2026-11-29"
CAL = ROOT / "calendar/trading_calendar.csv"
SM = ROOT / "security_master/security_master.csv"
SOURCES = {
    "chukul": ROOT / "data/staging/chukul_ohlcv_2015_2026",
    "sharesansar": ROOT / "data/staging/sharesansar_ohlcv_2015_2026",
}
EPS = 1e-9


def fnum(v):
    try:
        if v in (None, ""):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def load_calendar():
    dates = set()
    with open(CAL, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            d = (r.get("date") or "")[:10]
            st = (r.get("status") or "").lower()
            if START <= d <= END and "open" in st:
                dates.add(d)
    return sorted(dates), dates


def load_lifecycle():
    out = {}
    with open(SM, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sym = (r.get("symbol") or "").strip().upper()
            if sym:
                out[sym] = {
                    "lifecycle_first_trade": (r.get("first_executed_trade_date") or "")[:10],
                    "lifecycle_status": r.get("lifecycle_evidence_status") or "",
                    "lifecycle_valid_from": (r.get("lifecycle_valid_from") or "")[:10],
                }
    return out


def load_source(pattern_dir, vol_col="volume"):
    by_sym = defaultdict(list)
    market_dates = set()
    for p in sorted(pattern_dir.glob("*.csv")):
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                sym = (r.get("symbol") or "").strip().upper()
                d = (r.get("trade_date") or "")[:10]
                if not sym or not d:
                    continue
                row = {
                    "symbol": sym, "trade_date": d,
                    "open": fnum(r.get("open")), "high": fnum(r.get("high")),
                    "low": fnum(r.get("low")), "close": fnum(r.get("close")),
                    "volume": fnum(r.get(vol_col)),
                }
                by_sym[sym].append(row)
                market_dates.add(d)
    for sym in by_sym:
        by_sym[sym].sort(key=lambda x: x["trade_date"])
    return by_sym, market_dates


def gap_runs(expected, actual_set):
    missing = [d for d in expected if d not in actual_set]
    if not missing:
        return 0, 0, 0
    runs = 1
    longest = 1
    cur = 1
    exp_pos = {d: i for i, d in enumerate(expected)}
    for a, b in zip(missing, missing[1:]):
        if exp_pos[b] == exp_pos[a] + 1:
            cur += 1
            longest = max(longest, cur)
        else:
            runs += 1
            cur = 1
    return len(missing), runs, longest


def validate_source(name, path, cal_sorted, cal_set, lifecycle):
    by_sym, market_dates = load_source(path)
    geom_rows = []
    gap_rows = []
    total_rows = 0
    total_geom = 0
    for sym, rows in sorted(by_sym.items()):
        total_rows += len(rows)
        actual = {r["trade_date"] for r in rows}
        first, last = rows[0]["trade_date"], rows[-1]["trade_date"]
        lo = bisect.bisect_left(cal_sorted, max(first, START))
        hi = bisect.bisect_right(cal_sorted, min(last, END))
        expected = cal_sorted[lo:hi]
        n_miss, n_runs, longest = gap_runs(expected, actual)
        cov = (len(expected) - n_miss) / len(expected) if expected else 1.0
        lc = lifecycle.get(sym, {})
        gap_rows.append({
            "source": name, "symbol": sym, "first_bar": first, "last_bar": last,
            "n_bars": len(rows), "expected_sessions": len(expected),
            "missing_sessions": n_miss, "coverage_pct": round(100 * cov, 3),
            "gap_runs": n_runs, "longest_gap_run": longest,
            "lifecycle_first_trade": lc.get("lifecycle_first_trade", ""),
            "lifecycle_status": lc.get("lifecycle_status", ""),
            "review_flag": "REVIEW" if (n_miss and longest >= 5) or cov < 0.98 else "OK",
        })
        prev_close = None
        for r in rows:
            o, h, l, c = r["open"], r["high"], r["low"], r["close"]
            if None in (o, h, l, c):
                prev_close = c if c is not None else prev_close
                continue
            viol = []
            if h < l - EPS:
                viol.append("HIGH_LT_LOW")
            if o < l - EPS or o > h + EPS:
                viol.append("OPEN_OUTSIDE_RANGE")
            if c < l - EPS or c > h + EPS:
                viol.append("CLOSE_OUTSIDE_RANGE")
            if viol:
                total_geom += 1
                open_eq_prev = (prev_close is not None and o is not None
                                and abs(o - prev_close) < EPS)
                if "HIGH_LT_LOW" in viol:
                    cls = "HIGH_LT_LOW_REVIEW"
                elif "OPEN_OUTSIDE_RANGE" in viol and open_eq_prev:
                    cls = "OPEN_EQ_PREV_CLOSE_ATO"
                elif "OPEN_OUTSIDE_RANGE" in viol:
                    cls = "OPEN_OUTSIDE_REVIEW"
                else:
                    cls = "CLOSE_OUTSIDE_REVIEW"
                geom_rows.append({
                    "source": name, "symbol": sym, "trade_date": r["trade_date"],
                    "open": o, "high": h, "low": l, "close": c,
                    "prev_close": prev_close if prev_close is not None else "",
                    "violations": ";".join(viol), "open_eq_prev_close": open_eq_prev,
                    "classification": cls,
                })
            prev_close = c
    return {
        "rows": total_rows, "symbols": len(by_sym), "market_dates": market_dates,
        "geom_rows": geom_rows, "gap_rows": gap_rows, "total_geom": total_geom,
    }


def main():
    cal_sorted, cal_set = load_calendar()
    lifecycle = load_lifecycle()
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {"generated_at": "2026-11-29", "start": START, "end": END,
               "calendar_open_sessions": len(cal_set), "sources": {}}
    all_gap, all_geom = [], []
    union_market = set()
    for name, path in SOURCES.items():
        res = validate_source(name, path, cal_sorted, cal_set, lifecycle)
        all_gap.extend(res["gap_rows"])
        all_geom.extend(res["geom_rows"])
        union_market |= res["market_dates"]
        missing_market = sorted(cal_set - res["market_dates"])
        extra_market = sorted(res["market_dates"] - cal_set)
        summary["sources"][name] = {
            "rows": res["rows"], "symbols": res["symbols"],
            "market_dates": len(res["market_dates"]),
            "geometry_violations": res["total_geom"],
            "missing_market_dates": missing_market,
            "extra_market_dates": extra_market,
            "symbols_flagged_review": sum(1 for g in res["gap_rows"] if g["review_flag"] == "REVIEW"),
            "max_missing_sessions": max((g["missing_sessions"] for g in res["gap_rows"]), default=0),
        }
    # session adjudication candidates (union market vs calendar)
    sess_rows = []
    for d in sorted(cal_set - union_market):
        sess_rows.append({"scope": "MARKET", "source": "union",
                          "trade_date": d, "issue": "CALENDAR_OPEN_NO_SOURCE_BARS",
                          "detail": "calendar open session has zero bars in both extracts"})
    for d in sorted(union_market - cal_set):
        sess_rows.append({"scope": "MARKET", "source": "union",
                          "trade_date": d, "issue": "SOURCE_BARS_NOT_CALENDAR_OPEN",
                          "detail": "source has bars on a date not marked open in calendar"})

    def write_csv(path, fieldnames, rows):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames)
            w.writeheader()
            for r in rows:
                w.writerow(r)

    write_csv(OUT / "per_symbol_gap_ledger.csv",
              ["source", "symbol", "first_bar", "last_bar", "n_bars",
               "expected_sessions", "missing_sessions", "coverage_pct",
               "gap_runs", "longest_gap_run", "lifecycle_first_trade",
               "lifecycle_status", "review_flag"], all_gap)
    write_csv(OUT / "geometry_violation_classification.csv",
              ["source", "symbol", "trade_date", "open", "high", "low",
               "close", "prev_close", "violations", "open_eq_prev_close",
               "classification"], [g for g in all_geom if g])
    write_csv(OUT / "session_adjudication_candidates.csv",
              ["scope", "source", "trade_date", "issue", "detail"], sess_rows)
    (OUT / "validation_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2)[:3000])


if __name__ == "__main__":
    main()
