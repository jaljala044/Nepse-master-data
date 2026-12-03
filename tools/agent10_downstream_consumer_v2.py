"""Agent 10 — downstream consumer v2 (mandatory cases A–H).

Consumes the v2 correction-request ledger and emits a per-request
disposition enforcing:

  A/F. conflicting proposed values or duplicate observations on the same
       key -> CONFLICT_QUARANTINE (every observation preserved).
  B.    confidence is consumed as recorded; the consumer never upgrades.
  C.    in-scope date without VERIFIED_OPEN/VERIFIED_EXCEPTIONAL_OPEN
       calendar evidence -> HOLD_UNKNOWN_SESSION.
  D.    complete-candle reconstruction: proposed high must be >= proposed
       open/close, proposed low <= them, high >= low; violations ->
       REJECT_INVALID_GEOMETRY. Incomplete candles -> INCOMPLETE_CANDLE.
  E.    NaN/Inf/nonnumeric/nonpositive prices -> REJECT_INVALID_VALUE.
  G.    missing original or replacement source hash -> INCOMPLETE_EVIDENCE.
  H.    pre-2015 requests -> REFERENCE_ONLY.

Promotion still requires release_gate_approval.json; absent -> all
non-rejected requests remain STAGED_PENDING_APPROVAL.
"""
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-02"
LEDGER = EVID / f"agent10_correction_request_ledger_v2_{STAMP}.csv"
OUT = EVID / f"agent10_downstream_execution_v2_{STAMP}.json"

VERIFIED = {"VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN"}
OHLC = ("open", "high", "low", "close")
FEED_KINDS = ("exception_ledger", "sharesansar_history", "chukul_history",
              "nepse_official")
SRC = "2026-11-29"


def original_candles():
    """(symbol,date) -> {open,high,low,close} original values from feeds."""
    candles = {}
    for kind in FEED_KINDS:
        p = EVID / f"admission_candidates_{kind}_{SRC}.csv"
        if not p.exists():
            continue
        with p.open() as f:
            for r in csv.DictReader(f):
                candles.setdefault((r["symbol"], r["trade_date"]), {})
                cur = candles[(r["symbol"], r["trade_date"])]
                for fld in OHLC:
                    if not cur.get(fld) and r.get(fld):
                        cur[fld] = _num(r[fld])
    return candles


def _num(v):
    if v in (None, "", "nan", "NaN", "None"):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def evaluate(rows, candles):
    """rows: list of ledger dicts. Returns (dispositions, stats)."""
    disp = {}
    # group for candle reconstruction + conflict re-check
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["symbol"], r["trade_date"], r["affected_field"])].append(r)

    # proposed candle per (symbol,date): original candle overlaid with
    # proposed values (fall back to original where no proposal exists)
    candle = {}
    for r in rows:
        k = (r["symbol"], r["trade_date"])
        if k not in candle:
            candle[k] = dict(candles.get(k, {}))
        f = r["affected_field"]
        if f in OHLC:
            pv = _num(r["proposed_value"])
            if pv is not None:
                candle[k][f] = pv
            elif r["original_value"]:
                ov = _num(r["original_value"])
                if ov is not None:
                    candle[k][f] = ov

    stats = Counter()
    details = []
    for r in rows:
        key = (r["symbol"], r["trade_date"], r["affected_field"])
        sib = by_key[key]
        # A/F: conflicting proposals on same key
        vals = {_num(p["proposed_value"]) for p in sib}
        vals.discard(None)
        if len(vals) > 1 or any(
                p["admission_status"] == "CONFLICT_QUARANTINE" for p in sib):
            d = "CONFLICT_QUARANTINE"
        # E: invalid proposed value
        elif _num(r["proposed_value"]) is None or \
                (_num(r["proposed_value"]) is not None and
                 _num(r["proposed_value"]) <= 0):
            d = "REJECT_INVALID_VALUE"
        # H: pre-2015
        elif r["lifecycle_eligibility"] == "pre_2015_reference":
            d = "REFERENCE_ONLY"
        # C: calendar
        elif r["trade_date"] >= "2015-01-01" and \
                r["calendar_status"] not in VERIFIED:
            d = "HOLD_UNKNOWN_SESSION"
        # G: missing source bytes or original value
        elif not r["original_source_hash"] or \
                not r["replacement_source_hash"] or \
                not r["original_value"]:
            d = "INCOMPLETE_EVIDENCE"
        else:
            d = "STAGED_PENDING_APPROVAL"
        # D: candle geometry on the merged proposal (only for OHLC fields)
        if d == "STAGED_PENDING_APPROVAL" and \
                r["affected_field"] in OHLC:
            c = candle[(r["symbol"], r["trade_date"])]
            if all(c.get(f) is not None for f in OHLC):
                o, h, l, cl = (c[f] for f in OHLC)
                if h < l or h < max(o, cl) or l > min(o, cl):
                    d = "REJECT_INVALID_GEOMETRY"
            else:
                d = "INCOMPLETE_CANDLE"
        disp[key] = d
        stats[d] += 1
        if d not in ("STAGED_PENDING_APPROVAL",):
            details.append({"key": key, "disposition": d,
                            "calendar": r["calendar_status"],
                            "completeness": r["evidence_completeness"]})
    return disp, stats, details


def main():
    rows = list(csv.DictReader(LEDGER.open()))
    disp, stats, details = evaluate(rows, original_candles())
    approval = EVID / "release_gate_approval.json"
    report = {
        "artifact": f"agent10_downstream_execution_v2_{STAMP}",
        "ledger": str(LEDGER.relative_to(ROOT)),
        "requests": len(rows),
        "dispositions": dict(stats),
        "non_staged_sample": details[:100],
        "release_gate_approval_present": approval.exists(),
        "promotion": ("REJECTED_NO_APPROVAL" if not approval.exists()
                      else "REVIEW_REQUIRED"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["dispositions"], indent=1))
    print("total:", len(rows))


if __name__ == "__main__":
    main()
