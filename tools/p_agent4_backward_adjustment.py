#!/usr/bin/env python3
"""Agent-4 T01: backward-adjusted price series with explicit as-of dates.

Convention (standard backward adjustment): a corporate action with
effective/ex date E changes the price basis for bars ON/AFTER E. To put the
whole history on the latest basis, bars BEFORE E are multiplied by the
event factor; bars on/after E keep raw values. Multiple events compose as a
cumulative product over all events with event_date > trade_date.

Point-in-time safety: `as_of` bounds which events may be applied — an event
is usable only when as_of is None (full history) or event_date <= as_of.
This prevents future-event leakage when reconstructing what was knowable
at a past date.

Only VERIFIED events (factor decision "OK" from
p_agent4_adjustment_engine.compute_factor) are applied; HOLD events are
reported, never guessed. Raw inputs are never mutated; outputs carry
*_raw fields plus adjustment_factor_cum and adjustment_events.
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p_agent4_adjustment_engine import (  # noqa: E402
    _d, _f, compute_factor, detect_collisions, load_events)

ROOT = Path(__file__).resolve().parents[1]
OUT_SUFFIX = "_adj"


def verified_events(events):
    """Return (usable, held): usable have factor not None."""
    usable = [e for e in events if e.get("factor") is not None]
    held = [e for e in events if e.get("factor") is None]
    return usable, held


def backward_adjust(rows, events, as_of=None):
    """Backward-adjust OHLC rows.

    rows: dicts with symbol, trade_date, open/high/low/close (raw).
    events: engine decision dicts (symbol, event_date, factor, decision).
    as_of: 'YYYY-MM-DD' or None — events with event_date > as_of are
    invisible (leakage guard).

    Returns (out_rows, report). Each out row keeps raw values under
    *_raw plus adjusted open/high/low/close when any event applies.
    """
    cutoff = _d(as_of) if as_of else None
    usable, held = verified_events(events)
    by_sym = {}
    for e in usable:
        ed = _d(e["event_date"])
        if ed is None:
            continue
        if cutoff is not None and ed > cutoff:
            continue  # future relative to as_of — must not leak
        by_sym.setdefault(e["symbol"], []).append(e)
    for v in by_sym.values():
        v.sort(key=lambda e: e["event_date"])

    out, applied = [], []
    for r in rows:
        nr = dict(r)
        sym, td = r.get("symbol"), _d(r.get("trade_date"))
        if sym in by_sym and td is not None:
            prod, used = 1.0, []
            for e in by_sym[sym]:
                if td < _d(e["event_date"]):  # bar predates ex-date
                    prod *= e["factor"]
                    used.append(e)
            if used:
                for k in ("open", "high", "low", "close"):
                    v = _f(r.get(k))
                    if v is not None:
                        nr[k + "_raw"] = r.get(k)
                        nr[k] = round(v * prod, 4)
                nr["adjustment_factor_cum"] = round(prod, 10)
                nr["adjustment_events"] = ";".join(
                    f'{e["event_type"]}@{e["event_date"]}' for e in used)
                applied.append((sym, str(td), round(prod, 10)))
        out.append(nr)
    report = {
        "as_of": as_of,
        "events_applied": sorted({(e["symbol"], e["event_date"],
                                   e["event_type"], e["factor"])
                                  for e in usable}),
        "events_held": [{"symbol": e["symbol"], "event_type": e["event_type"],
                         "event_date": e["event_date"],
                         "decision": e["decision"]} for e in held],
        "events_excluded_future": sorted(
            {(e["symbol"], e["event_date"], e["event_type"])
             for e in usable if cutoff is not None
             and _d(e["event_date"]) and _d(e["event_date"]) > cutoff}),
        "rows_adjusted": len(applied),
        "sample_adjustments": applied[:20],
        "admitted_records": 0,
    }
    return out, report


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ca", default=str(ROOT / "verified/corporate_actions"
                                         "/corporate_actions.csv"))
    ap.add_argument("--bars", help="CSV with symbol,trade_date,OHLC")
    ap.add_argument("--as-of", default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    events = detect_collisions(load_events(args.ca))
    if args.check or not args.bars:
        usable, held = verified_events(events)
        print(json.dumps({"usable": usable, "held": held}, indent=2,
                         default=str))
        return 0
    rows = list(csv.DictReader(open(args.bars, newline="",
                                    encoding="utf-8-sig")))
    out, report = backward_adjust(rows, events, as_of=args.as_of)
    report["output_rows"] = len(out)
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
