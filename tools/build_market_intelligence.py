"""P9.4/P9.5/P9.8 market intelligence from verified partitions.

1. market_breadth_daily.csv — per trade_date: advancing / declining /
   unchanged symbol counts and advance ratio, from verified OHLCV daily.
2. broker_net_position_summary.csv — per broker_number across all
   verified broker daily rows: gross buy/sell qty+amount, net position,
   active days, distinct symbols.
3. broker_symbol_net_leaders.csv — per symbol, the broker with the
   largest absolute net_amount and its direction (accumulation vs
   distribution leader), plus runner-up gap.

Transaction-based net flows only — NOT beneficial ownership (P9 note).
Streaming; review-only outputs under verified/ (UNVERIFIED_SOURCE_ONLY
provenance inherited from floorsheet-derived broker summaries).
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window, EXCLUDED_LABEL

ROOT = Path(__file__).resolve().parent.parent
OHLCV_GLOB = "verified/ohlcv/daily/ohlcv_verified_*.csv"
BROKER_GLOB = "verified/broker/daily/broker_daily_*.csv"

BREADTH_OUT = ROOT / "verified/market_sentiment/market_breadth_daily.csv"
BROKER_OUT = ROOT / "verified/broker/broker_net_position_summary.csv"
LEADERS_OUT = ROOT / "verified/broker/broker_symbol_net_leaders.csv"
REPORT_OUT = ROOT / "reports/market_intelligence_summary.json"


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def breadth():
    # per symbol: sorted closes -> prev close comparison per date
    by_sym = defaultdict(list)
    for p in sorted(ROOT.glob(OHLCV_GLOB)):
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                c = _f(r.get("close"))
                d = r.get("trade_date") or ""
                if c is None or not d or record_in_window(d):
                    continue
                by_sym[r["symbol"]].append((d, c))
    per_date = defaultdict(lambda: [0, 0, 0])  # adv, dec, unch
    for sym, rows in by_sym.items():
        rows.sort()
        prev = None
        for d, c in rows:
            if prev is not None:
                if c > prev:
                    per_date[d][0] += 1
                elif c < prev:
                    per_date[d][1] += 1
                else:
                    per_date[d][2] += 1
            prev = c
    with open(BREADTH_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["trade_date", "advancing", "declining", "unchanged",
                    "total_compared", "advance_pct"])
        for d in sorted(per_date):
            a, dec, u = per_date[d]
            tot = a + dec + u
            w.writerow([d, a, dec, u, tot,
                        round(100.0 * a / tot, 2) if tot else ""])
    return len(per_date)


def broker_totals():
    agg = defaultdict(lambda: [0.0] * 8 + [set(), set()])
    # buy_qty,sell_qty,buy_amt,sell_amt,net_amt,days,symbols_count
    days = defaultdict(set)
    syms = defaultdict(set)
    for p in sorted(ROOT.glob(BROKER_GLOB)):
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                b = r.get("broker_number")
                if not b:
                    continue
                a = agg[b]
                a[0] += _f(r.get("buy_quantity")) or 0.0
                a[1] += _f(r.get("sell_quantity")) or 0.0
                a[2] += _f(r.get("buy_amount")) or 0.0
                a[3] += _f(r.get("sell_amount")) or 0.0
                a[4] += _f(r.get("net_amount")) or 0.0
                a[5] += 1
                days[b].add(r.get("date"))
                syms[b].add(r.get("symbol"))
    with open(BROKER_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["broker_number", "buy_quantity", "sell_quantity",
                    "net_quantity", "buy_amount", "sell_amount",
                    "net_amount", "row_count", "active_days",
                    "distinct_symbols", "net_position_class",
                    "verification_status"])
        for b, a in sorted(agg.items(), key=lambda kv: -abs(kv[1][4])):
            cls = ("NET_ACCUMULATOR" if a[4] > 0 else
                   "NET_DISTRIBUTOR" if a[4] < 0 else "FLAT")
            w.writerow([b, int(a[0]), int(a[1]), int(a[0] - a[1]),
                        round(a[2], 2), round(a[3], 2), round(a[4], 2),
                        a[5], len(days[b]), len(syms[b]), cls,
                        "UNVERIFIED_SOURCE_ONLY"])
    return len(agg)


def symbol_leaders():
    # per (symbol, broker): net_amount; then pick leader per symbol
    net = defaultdict(float)
    for p in sorted(ROOT.glob(BROKER_GLOB)):
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                k = (r.get("symbol"), r.get("broker_number"))
                if None in k or "" in k:
                    continue
                net[k] += _f(r.get("net_amount")) or 0.0
    best = {}
    second = {}
    for (sym, b), v in net.items():
        cur = best.get(sym)
        if cur is None or abs(v) > abs(cur[1]):
            second[sym] = cur
            best[sym] = (b, v)
        elif second.get(sym) is None or abs(v) > abs(second[sym][1]):
            second[sym] = (b, v)
    with open(LEADERS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "leading_broker", "leading_net_amount",
                    "leading_direction", "runner_up_broker",
                    "runner_up_net_amount", "verification_status"])
        for sym, (b, v) in sorted(best.items()):
            s = second.get(sym)
            w.writerow([sym, b, round(v, 2),
                        "ACCUMULATOR" if v > 0 else "DISTRIBUTOR",
                        s[0] if s else "", round(s[1], 2) if s else "",
                        "UNVERIFIED_SOURCE_ONLY"])
    return len(best)


def main():
    nb = breadth()
    print("breadth dates:", nb, flush=True)
    nn = broker_totals()
    print("brokers:", nn, flush=True)
    nl = symbol_leaders()
    print("symbols with leader:", nl, flush=True)
    REPORT_OUT.write_text(json.dumps({
        "generated_at": "2026-11-29",
        "breadth_dates": nb,
        "brokers": nn,
        "symbols_with_net_leader": nl,
        "outputs": [str(BREADTH_OUT), str(BROKER_OUT), str(LEADERS_OUT)],
        "note": ("transaction-based net flows, not beneficial ownership; "
                 "broker outputs inherit UNVERIFIED_SOURCE_ONLY status"),
    }, indent=2))


if __name__ == "__main__":
    main()
