"""Agent-4 T10 — corporate-action adjustment-factor engine.

Computes price-basis adjustment factors for VERIFIED corporate-action
events only. Raw and adjusted prices are always kept separate; factors
are cumulative products applied to bars on/after the event (ex) date.

Factor formulas (verified against the 3 curated events in
verified/corporate_actions/corporate_actions.csv):

  BONUS ratio r        -> factor = 1 / (1 + r)          (LBBL 3% -> 0.970875)
  SPLIT ratio r:1      -> factor = 1 / r                (1:5 split -> 0.2)
  CONSOLIDATION r:1    -> factor = r                    (5:1 -> 5.0)
  RIGHTS q:P at ref M  -> factor = (M + q*P) / (M*(1+q)) (DORDI -> 0.583472)

Every event must carry event_date, event_type and the fields its
formula needs; anything else is HOLD — never guessed. Events are
rejected (not silently skipped) when:
  - event_date missing/unparseable
  - required ratio/price fields missing
  - factor outside sane bounds (0.01..100)
  - two verified events for the same symbol on the same date
    (double-adjustment guard — both are flagged, neither applied)

Future-event leakage: apply_factors only adjusts bars with
trade_date >= event_date; earlier bars are untouched.
"""
import argparse
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CA_CSV = ROOT / "verified/corporate_actions/corporate_actions.csv"
BOUNDS = (0.01, 100.0)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _d(s):
    try:
        return datetime.strptime(str(s).strip()[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def compute_factor(ev):
    """Return (factor, reason). factor=None -> HOLD."""
    et = (ev.get("event_type") or "").strip().upper()
    ed = _d(ev.get("event_date"))
    if ed is None:
        return None, "HOLD:missing_event_date"
    ratio = _f(ev.get("quantity_ratio"))
    if ratio is None:
        return None, "HOLD:missing_quantity_ratio"
    if et == "BONUS":
        f = 1.0 / (1.0 + ratio)
    elif et == "SPLIT":
        f = 1.0 / ratio if ratio else None
    elif et == "CONSOLIDATION":
        f = ratio
    elif et == "RIGHTS":
        sub = _f(ev.get("subscription_price_npr"))
        ref = _f(ev.get("reference_price_npr") or ev.get("adjusted_base_npr"))
        # reference_price_npr = pre-event market price M
        if sub is None or ref is None or ref <= 0:
            return None, "HOLD:missing_rights_prices"
        f = (ref + ratio * sub) / (ref * (1.0 + ratio))
    else:
        return None, f"HOLD:unsupported_event_type:{et or 'blank'}"
    if f is None or not (BOUNDS[0] <= f <= BOUNDS[1]):
        return None, f"HOLD:factor_out_of_bounds:{f}"
    return round(f, 10), "OK"


def load_events(path=CA_CSV):
    """Load curated events -> list of decision dicts."""
    out = []
    if not Path(path).exists():
        return out
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            factor, reason = compute_factor(r)
            out.append({"symbol": r.get("symbol"), "event_type": r.get("event_type"),
                        "announced_date": r.get("announced_date"),
                        "event_date": r.get("event_date"),
                        "quantity_ratio": r.get("quantity_ratio"),
                        "factor": factor, "decision": reason,
                        "source": r.get("source"), "notes": r.get("notes")})
    return out


def detect_collisions(events):
    """Flag same-symbol same-event_date pairs (double-adjustment risk)."""
    seen = {}
    for e in events:
        if e["factor"] is None:
            continue
        k = (e["symbol"], e["event_date"])
        if k in seen:
            seen[k].append(e)
        else:
            seen[k] = [e]
    for k, grp in seen.items():
        if len(grp) > 1:
            for e in grp:
                e["decision"] = "HOLD:duplicate_event_date"
                e["factor"] = None
    return events


def apply_factors(rows, events):
    """Adjust OHLCV rows. rows: iterable of dicts with symbol,trade_date,
    open,high,low,close. Returns (adjusted_rows, applied, held).

    adjusted_rows carry *_raw originals plus adjusted values; raw inputs
    are never mutated. Events apply cumulatively per symbol in date
    order; a bar is adjusted by the product of factors of all events
    with event_date <= trade_date.
    """
    by_sym = {}
    for e in events:
        if e["factor"] is not None:
            by_sym.setdefault(e["symbol"], []).append(e)
    for v in by_sym.values():
        v.sort(key=lambda e: e["event_date"])
    applied, held = [], []
    out = []
    for r in rows:
        sym, td = r.get("symbol"), _d(r.get("trade_date"))
        nr = dict(r)
        if sym in by_sym and td is not None:
            prod = 1.0
            used = []
            for e in by_sym[sym]:
                ed = _d(e["event_date"])
                if ed is not None and td >= ed:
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
                applied.append((sym, td.isoformat(), len(used)))
        out.append(nr)
    for e in events:
        if e["factor"] is None:
            held.append({"symbol": e["symbol"], "event_type": e["event_type"],
                         "event_date": e["event_date"], "decision": e["decision"]})
    return out, applied, held


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ca", default=str(CA_CSV))
    ap.add_argument("--check", action="store_true",
                    help="print factor decisions and exit")
    args = ap.parse_args()
    events = detect_collisions(load_events(args.ca))
    if args.check:
        print(json.dumps(events, indent=2))
        return


if __name__ == "__main__":
    sys.exit(main())
