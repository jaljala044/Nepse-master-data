"""Floorsheet-vs-exception-ledger join for modern (>=2024) OHLCV keys.

For each exception-ledger key whose date falls inside floorsheet coverage,
aggregates the day's per-contract trade prints into a derived daily bar
(first/last rate by print order, min/max rate, summed quantity) from TWO
independent floorsheet captures — the HF urekmazino69 archive
(data/staging/hf_floorsheet/*.csv.gz) and the samir 2026-04 capture
(data/staging/samir_floorsheet_2026-04/*.csv) — then compares the derived
bar against the ledger OHLC.

Review-only: floorsheet prints are trade prices, not the official daily
bar; derived open/close are proxies. Nothing is admitted or promoted —
the artifact only prioritizes which exception keys have primary-grade
corroboration for the ATO field-resolution pass.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

LEDGER = "evidence/ohlcv_exception_recovery_ledger_2026-11-28.csv"
HF_DIR = "data/staging/hf_floorsheet"
SAMIR_DIR = "data/staging/samir_floorsheet_2026-04"
OUT_FIELDS = ["symbol", "date", "source", "ledger_open", "ledger_high",
              "ledger_low", "ledger_close",
              "fs_trades", "fs_first_rate", "fs_high_rate", "fs_low_rate",
              "fs_last_rate", "fs_volume",
              "open_match", "high_match", "low_match", "close_match",
              "open_within_fs_range", "derived_bar", "agreement"]


def _num(v):
    try:
        f = float(str(v).replace(",", ""))
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def aggregate_hf(path):
    """date -> symbol -> aggregated trade stats from an HF floorsheet day."""
    out = defaultdict(lambda: {"n": 0, "rates": [], "qty": 0.0})
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            sym = r.get("stock_symbol")
            rate = _num(r.get("rate"))
            qty = _num(r.get("quantity"))
            if not sym or rate is None:
                continue
            d = out[sym]
            d["n"] += 1
            d["rates"].append(rate)
            d["qty"] += qty or 0
    return out


def aggregate_samir(path):
    # samir files are not in chronological order; sort prints by
    # contract_no so first/last rates mean open/close proxies.
    out = defaultdict(lambda: {"n": 0, "prints": [], "qty": 0.0})
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sym = r.get("stock_symbol")
            rate = _num(r.get("rate"))
            qty = _num(r.get("quantity"))
            if not sym or rate is None:
                continue
            d = out[sym]
            d["n"] += 1
            d["prints"].append((r.get("contract_no", ""), rate))
            d["qty"] += qty or 0
    for d in out.values():
        d["rates"] = [rate for _, rate in sorted(d["prints"])]
    return out


def bar(stats):
    rates = stats["rates"]
    return {"trades": stats["n"], "first": rates[0], "high": max(rates),
            "low": min(rates), "last": rates[-1],
            "volume": int(stats["qty"]) if stats["qty"] == int(stats["qty"]) else stats["qty"]}


def eq(a, b):
    return _num(a) == _num(b)


def run(root, stamp):
    root = Path(root)
    ledger = [r for r in csv.DictReader(
        io.StringIO((root / LEDGER).read_text(encoding="utf-8-sig")))
        if r["date"] >= "2024-01-01"]

    # date -> source -> symbol -> stats (only days present in the ledger)
    needed_days = {r["date"] for r in ledger}
    days = defaultdict(dict)
    for day in sorted(needed_days):
        p = root / HF_DIR / f"{day}.csv.gz"
        if p.is_file():
            try:
                days[day]["hf"] = aggregate_hf(p)
            except (OSError, EOFError, csv.Error):
                continue
        s = root / SAMIR_DIR / f"floorsheet_{day}.csv"
        if s.is_file():
            try:
                days[day]["samir"] = aggregate_samir(s)
            except (OSError, csv.Error):
                continue

    out_rows = []
    verdicts = Counter()
    for r in ledger:
        day, sym = r["date"], r["symbol"]
        srcs = days.get(day, {})
        if not srcs:
            for src in ("hf", "samir"):
                out_rows.append({"symbol": sym, "date": day, "source": src,
                                 "agreement": "NO_FLOORSHEET_DAY"})
            verdicts["NO_FLOORSHEET_DAY"] += 1
            continue
        for src in ("hf", "samir"):
            stats = srcs.get(src, {}).get(sym)
            if stats is None or stats["n"] == 0:
                out_rows.append({"symbol": sym, "date": day, "source": src,
                                 "agreement": "NO_TRADES_FOR_SYMBOL"})
                verdicts["NO_TRADES_FOR_SYMBOL"] += 1
                continue
            b = bar(stats)
            matches = {"open": eq(b["first"], r["open"]),
                       "high": eq(b["high"], r["high"]),
                       "low": eq(b["low"], r["low"]),
                       "close": eq(b["last"], r["close"])}
            n = sum(matches.values())
            agreement = ("FULL_BAR_MATCH" if n == 4 else
                         "THREE_FIELD_MATCH" if n == 3 else
                         "TWO_FIELD_MATCH" if n == 2 else
                         "ONE_FIELD_MATCH" if n == 1 else "NO_FIELD_MATCH")
            lo = min(b["low"], b["high"])
            hi = max(b["low"], b["high"])
            open_in_range = lo <= _num(r["open"]) <= hi if _num(r["open"]) is not None else None
            verdicts[agreement] += 1
            out_rows.append({
                "symbol": sym, "date": day, "source": src,
                "ledger_open": r["open"], "ledger_high": r["high"],
                "ledger_low": r["low"], "ledger_close": r["close"],
                "fs_trades": b["trades"], "fs_first_rate": b["first"],
                "fs_high_rate": b["high"], "fs_low_rate": b["low"],
                "fs_last_rate": b["last"], "fs_volume": b["volume"],
                "open_match": matches["open"], "high_match": matches["high"],
                "low_match": matches["low"], "close_match": matches["close"],
                "open_within_fs_range": open_in_range,
                "derived_bar": f"{b['first']}/{b['high']}/{b['low']}/{b['last']}",
                "agreement": agreement,
            })

    csv_path = root / f"evidence/floorsheet_exception_join_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=OUT_FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path.write_bytes(data)

    summary = {
        "kind": "floorsheet_exception_join", "stamp": stamp,
        "ledger": LEDGER, "ledger_keys_2024plus": len(ledger),
        "floorsheet_days": {d: sorted(s) for d, s in sorted(days.items())},
        "verdicts": dict(verdicts),
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Review-only. Floorsheet-derived bars are trade-print proxies; "
                "no field is certified and no record is admitted.",
    }
    sum_path = root / f"evidence/floorsheet_exception_join_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)),
            "keys": len(ledger), "verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
