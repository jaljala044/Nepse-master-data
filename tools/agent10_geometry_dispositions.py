#!/usr/bin/env python3
"""AGENT 10 — per-record invalid-geometry disposition report (round 4 T03).

For every ledger request the v3 consumer rejects as
REJECT_INVALID_GEOMETRY, emit the full audit record required by the
assignment: security id, trading date, original OHLC, proposed
replacement field+value, complete reconstructed candle, source
lineage, raw artifact hash, price basis, corporate-action
restrictions, the exact geometry violation, and final disposition.

Geometry is NEVER repaired by inventing high/low values; violations
are classified by cause:
  ORIGINAL_CANDLE_INVALID      the bound original feed candle itself
                               violates h>=l / h>=max(o,c) / l<=min(o,c)
  PROPOSED_VALUE_INCOMPATIBLE  a single-field proposal cannot coexist
                               with the original candle geometry
  CROSS_FIELD_INCONSISTENT     the request set for this candle mixes
                               proposals whose combined OHLC is invalid

Read-only: consumes ledger v3 + consumer v3 loaders; writes
evidence/agent10_invalid_geometry_dispositions_2026-12-03.{csv,json}.
"""
import csv
import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_downstream_consumer_v3 as C  # noqa: E402

EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT_JSON = EVID / f"agent10_invalid_geometry_dispositions_{STAMP}.json"
OUT_CSV = EVID / f"agent10_invalid_geometry_dispositions_{STAMP}.csv"

OHLC = C.OHLC


def _violations(c):
    """Return list of violated invariants for a complete OHLC candle."""
    if any(c.get(f) is None for f in OHLC):
        return ["INCOMPLETE_CANDLE"]
    o, h, l, cl = (c[f] for f in OHLC)
    v = []
    if h < l:
        v.append("high_below_low")
    if h < max(o, cl):
        v.append("high_below_open_or_close")
    if l > min(o, cl):
        v.append("low_above_open_or_close")
    return v


def main():
    rows = list(csv.DictReader(C.LEDGER.open()))
    candles = C.original_candles()
    disp, stats, _ = C.evaluate(rows, candles)

    # rebuild the same per-(feed,lineage) reconstructed candles the
    # consumer used, keeping the candle-source audit trail
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["symbol"], r["trade_date"], r["affected_field"])].append(r)

    lineage_candles = defaultdict(dict)
    for r in rows:
        feed = C._orig_feed(r) or "exception_ledger"
        lin = r["source_lineage"] or "UNKNOWN"
        ck = (r["symbol"], r["trade_date"], feed, lin)
        if ck not in lineage_candles:
            base = candles.get((feed, r["symbol"], r["trade_date"]))
            base_feed = feed
            if base is None:
                for alt in ("exception_ledger", "sharesansar_history",
                            "chukul_history"):
                    if alt != feed and candles.get(
                            (alt, r["symbol"], r["trade_date"])):
                        base = candles[(alt, r["symbol"],
                                        r["trade_date"])]
                        base_feed = alt
                        break
            lineage_candles[ck] = dict(base or {})
            lineage_candles[ck]["_candle_feed"] = base_feed
        f = r["affected_field"]
        if f in OHLC:
            pv = C._num(r["proposed_value"])
            if pv is not None:
                lineage_candles[ck][f] = pv
            elif r["original_value"]:
                ov = C._num(r["original_value"])
                if ov is not None:
                    lineage_candles[ck][f] = ov

    rejects = [r for r in rows
               if disp[(r["symbol"], r["trade_date"],
                        r["affected_field"])] == "REJECT_INVALID_GEOMETRY"]

    out = []
    for r in rejects:
        feed = C._orig_feed(r) or "exception_ledger"
        lin = r["source_lineage"] or "UNKNOWN"
        ck = (r["symbol"], r["trade_date"], feed, lin)
        candle = lineage_candles[ck]
        orig_feed_name = candle.get("_candle_feed", feed)
        orig = candles.get((orig_feed_name, r["symbol"],
                            r["trade_date"])) or {}
        orig_viol = _violations(orig) if orig else ["NO_ORIGINAL_CANDLE"]
        recon_viol = _violations(candle)
        if orig_viol and orig_viol != ["INCOMPLETE_CANDLE"]:
            cause = "ORIGINAL_CANDLE_INVALID"
        elif len({p["source_lineage"] for p in
                  by_key[(r["symbol"], r["trade_date"],
                          r["affected_field"])]}) > 1:
            cause = "CROSS_FIELD_INCONSISTENT"
        else:
            cause = "PROPOSED_VALUE_INCOMPATIBLE"
        out.append({
            "security_id": r["security_id"],
            "symbol": r["symbol"],
            "trade_date": r["trade_date"],
            "affected_field": r["affected_field"],
            "original_ohlc": {f: str(orig.get(f)) for f in OHLC},
            "original_candle_feed": orig_feed_name,
            "original_candle_violations": orig_viol,
            "proposed_value": r["proposed_value"],
            "reconstructed_ohlc": {f: str(candle.get(f)) for f in OHLC},
            "source_lineage": lin,
            "replacement_source_hash": r["replacement_source_hash"],
            "original_source_hash": r["original_source_hash"],
            "price_basis": r["price_basis"],
            "corporate_action_restrictions":
                r["corporate_action_restrictions"],
            "geometry_violation": recon_viol,
            "violation_cause": cause,
            "confidence": r["confidence"],
            "population": r["population"],
            "disposition": "REJECT_INVALID_GEOMETRY",
            "note": "no high/low invented; candle left unchanged",
        })

    report = {
        "artifact": f"agent10_invalid_geometry_dispositions_{STAMP}",
        "ledger": str(C.LEDGER.relative_to(ROOT)),
        "consumer": "tools/agent10_downstream_consumer_v3.py",
        "geometry_rejects": len(out),
        "disposition_counts": dict(stats),
        "cause_counts": {},
        "records": out,
        "admitted_records": 0,
        "research_only": True,
    }
    for rec in out:
        report["cause_counts"][rec["violation_cause"]] = \
            report["cause_counts"].get(rec["violation_cause"], 0) + 1
    OUT_JSON.write_text(json.dumps(report, indent=1) + "\n")
    fields = ["security_id", "symbol", "trade_date", "affected_field",
              "original_ohlc", "proposed_value", "reconstructed_ohlc",
              "source_lineage", "replacement_source_hash",
              "price_basis", "corporate_action_restrictions",
              "geometry_violation", "violation_cause", "disposition"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for rec in out:
            w.writerow({k: (json.dumps(rec[k]) if isinstance(rec[k], dict)
                            else rec[k]) for k in fields})
    print(json.dumps({"rejects": len(out),
                      "causes": report["cause_counts"]}, indent=1))


if __name__ == "__main__":
    main()
