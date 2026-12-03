#!/usr/bin/env python3
"""P328 — reconcile recovered official sessions (2026-08-27..11-27)
against independent local sources.

Sources compared per symbol-date:
  - srijan_nepse_data daily CSV (NEPSE-history lineage): O/H/L/C/V/T
  - chukul_floorsheet bydate tape (transaction-level): H/L/V/T/txn_count
    only — O/C NOT comparable (execution chronology unverified, F02)
  - ShareSansar per-symbol history JSONs (continuous_ingest raw store):
    O/H/L/C/V/T where the symbol-date is present

Every comparison record carries source provenance; conflicts are
preserved, never first-source selected. Research-only: admitted_records=0.

Usage: python3 tools/p328_recovered_session_reconciliation.py
"""
import csv
import gzip
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STG = Path("data/staging/continuous_ingest")
if not (STG / "raw").exists():
    import os
    STG = Path(os.environ.get(
        "NEPSE_STAGING_ROOT",
        "/Users/mac/Desktop/Nepse Elite V3.01/"
        "Nepse-master-data/data/staging/continuous_ingest"))
ARCH = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
            "Nepse-master-data/data/staging")


def D(x):
    try:
        v = Decimal(str(x))
        return v if v.is_finite() else None
    except Exception:
        return None


def load_official(day):
    p = STG / "raw/nepse_official_today_price" / f"{day}.json"
    if not p.exists():
        return {}
    raw = json.loads(p.read_bytes())
    if isinstance(raw, str):
        raw = json.loads(raw)
    out = {}
    for r in raw.get("content", []):
        if not isinstance(r, dict):
            continue
        sym = r.get("symbol")
        if not sym:
            continue
        out[sym] = {
            "open": D(r.get("openPrice")), "high": D(r.get("highPrice")),
            "low": D(r.get("lowPrice")), "close": D(r.get("closePrice")),
            "volume": D(r.get("totalTradedQuantity")),
            "turnover": D(r.get("totalTradedValue")),
            "txn_count": D(r.get("totalTrades")),
            "security_id": r.get("securityId"),
            "last_updated": r.get("lastUpdatedTime"),
            "business_date": r.get("businessDate"),
        }
    return out


def load_srijan(day):
    p = ARCH / "srijan_nepse_data/daily" / day[:4] / f"{day}.csv"
    out = {}
    if not p.exists():
        return out
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("date") != day:
                continue
            out[r["symbol"]] = {
                "open": D(r.get("open")), "high": D(r.get("high")),
                "low": D(r.get("low")), "close": D(r.get("close")),
                "volume": D(r.get("volume")), "turnover": D(r.get("turnover")),
            }
    return out


def load_chukul_tape(day):
    """Order-independent tape aggregates: H/L/V/T/txn_count only."""
    p = ARCH / "chukul_floorsheet/bydate" / f"{day}.json"
    out = {}
    if not p.exists():
        return out
    txns = json.loads(p.read_bytes())
    if isinstance(txns, dict):
        txns = txns.get("transactions", txns.get("data", []))
    for t in txns:
        if not isinstance(t, dict):
            continue
        sym = t.get("symbol")
        if not sym:
            continue
        rate, qty, amt = D(t.get("rate")), D(t.get("quantity")), \
            D(t.get("amount"))
        e = out.setdefault(sym, {"high": None, "low": None, "volume":
                                 Decimal(0), "turnover": Decimal(0),
                                 "txn_count": 0})
        if rate is not None:
            e["high"] = rate if e["high"] is None or rate > e["high"] \
                else e["high"]
            e["low"] = rate if e["low"] is None or rate < e["low"] \
                else e["low"]
        if qty is not None:
            e["volume"] += qty
        if amt is not None:
            e["turnover"] += amt
        e["txn_count"] += 1
    return out


def load_sharesansar(day):
    """ShareSansar per-symbol history rows for one date."""
    out = {}
    d = STG / "raw/sharesansar_history"
    if not d.exists():
        return out
    cols = ["d", "o", "h", "l", "c", "ltp", "vwap", "vol", "to", "dp"]
    for p in d.glob("*.json"):
        try:
            j = json.loads(p.read_bytes())
        except Exception:
            continue
        rows = j.get("rows") if isinstance(j, dict) else None
        if not rows:
            continue
        for row in rows:
            if not isinstance(row, list) or row[0] != day:
                continue
            rec = dict(zip(cols, row))
            sym = j.get("symbol") or p.stem
            out[sym] = {
                "open": D(rec.get("o")), "high": D(rec.get("h")),
                "low": D(rec.get("l")), "close": D(rec.get("c")),
                "volume": D(rec.get("vol")), "turnover": D(rec.get("to")),
            }
            break
    return out


def compare_fields(off, other, fields):
    """Return (agreements, conflicts, missing_other)."""
    agree = conflict = miss = 0
    diffs = []
    for f in fields:
        ov, sv = off.get(f), other.get(f)
        if sv is None:
            miss += 1
        elif ov == sv:
            agree += 1
        else:
            conflict += 1
            diffs.append({"field": f, "official": str(ov),
                          "source": str(sv)})
    return agree, conflict, miss, diffs


def reconcile_day(day):
    off = load_official(day)
    srj = load_srijan(day)
    chk = load_chukul_tape(day)
    sss = load_sharesansar(day)
    res = {"date": day, "official_symbols": len(off),
           "sources": {}, "conflicts": []}
    for name, table, fields in (
            ("srijan_daily", srj,
             ("open", "high", "low", "close", "volume", "turnover")),
            ("chukul_tape_hlvt", chk,
             ("high", "low", "volume", "turnover", "txn_count")),
            ("sharesansar_history", sss,
             ("open", "high", "low", "close", "volume", "turnover"))):
        st = {"compared_symbols": 0, "missing_in_source": 0,
              "agree_fields": 0, "conflict_fields": 0,
              "missing_fields": 0, "conflict_symbols": []}
        for sym, o in off.items():
            other = table.get(sym)
            if other is None:
                st["missing_in_source"] += 1
                continue
            st["compared_symbols"] += 1
            a, c, m, diffs = compare_fields(o, other, fields)
            st["agree_fields"] += a
            st["conflict_fields"] += c
            st["missing_fields"] += m
            if diffs:
                st["conflict_symbols"].append(
                    {"symbol": sym, "diffs": diffs[:8]})
        res["sources"][name] = st
        for cs in st["conflict_symbols"][:50]:
            res["conflicts"].append({"source": name, "date": day,
                                     **cs})
    return res


def main():
    dates = sorted(json.load(open("/tmp/p325_acq_results.json")).keys()) \
        if Path("/tmp/p325_acq_results.json").exists() else []
    if not dates:
        # fall back: all official raw dates after 2026-08-26
        dates = sorted(p.stem for p in
                       (STG / "raw/nepse_official_today_price")
                       .glob("2026-*.json")
                       if p.stem >= "2026-08-27")
    days = [reconcile_day(d) for d in dates]
    tot = {"dates": len(days),
           "official_symbol_records": sum(d["official_symbols"]
                                          for d in days),
           "sources": {}}
    for d in days:
        for s, st in d["sources"].items():
            t = tot["sources"].setdefault(s, {"compared_symbols": 0,
                                              "missing_in_source": 0,
                                              "agree_fields": 0,
                                              "conflict_fields": 0,
                                              "missing_fields": 0})
            for k in t:
                t[k] += st[k]
    out = {"artifact": "p328_recovered_session_reconciliation",
           "generated": "2026-12-03", "admitted_records": 0,
           "scope": "44 official sessions recovered 2026-08-27..11-27",
           "method": ("per symbol-date field comparison; chukul tape "
                      "H/L/V/T/txn_count only (chronology unverified); "
                      "conflicts preserved, no first-source selection"),
           "totals": tot, "days": days}
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/p328_recovered_session_reconciliation_2026-12-03.json"
         ).write_text(json.dumps(out, indent=1))
    print(json.dumps(tot, indent=1))


if __name__ == "__main__":
    sys.exit(main())
