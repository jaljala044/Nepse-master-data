#!/usr/bin/env python3
"""Agent-4 T02 — authenticated adjustment engine (C16–C19).

Wraps p_agent4_backward_adjustment with an authentication gate. An event
may influence an adjusted series ONLY when all of the following hold:

  C16 authenticated event   — verification_status in VERIFIED_STATUSES
                               (DECLARED_UNATTESTED / proposed / cancelled
                               never pass)
  C17 verified units        — unit_verified is True or unit is an
                               explicit verified enum; raw inferred units
                               are rejected
  C18 effective date        — event_date (ex/effective date) present and
                               parseable; announcement/book-close dates
                               are NOT substitutes
  C19 evidence + availability — source_sha256 present (64-hex) and
                               available_at/announced timestamp present;
                               when as_of is given, available_at must be
                               <= as_of (a later-announced event cannot
                               leak into a point-in-time reconstruction)

as_of validation: must parse as YYYY-MM-DD and must not be in the future
relative to run date (configurable `today` for tests). Rows with
trade_date > as_of are excluded from output when strict_pit=True —
future observations cannot enter historical calculations.

Raw inputs are never mutated; adjusted outputs keep *_raw fields.
"""
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p_agent4_backward_adjustment import backward_adjust  # noqa: E402
from p_agent4_adjustment_engine import _d  # noqa: E402

VERIFIED_STATUSES = {"VERIFIED", "AUTHENTICATED", "VERIFIED_PRIMARY",
                     "VERIFIED_SECONDARY"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _parse_ts(s):
    if not s:
        return None
    s = str(s).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None


def authenticate_event(ev, as_of=None, today=None):
    """Return (ok, reasons[]). Reasons list every failed gate."""
    reasons = []
    status = str(ev.get("verification_status") or "").upper()
    if status not in VERIFIED_STATUSES:
        reasons.append(f"C16:unverified_status:{status or 'missing'}")

    unit_ok = ev.get("unit_verified") is True or \
        str(ev.get("unit_status") or "").upper() in \
        {"VERIFIED", "AUTHENTICATED"}
    if not unit_ok:
        reasons.append("C17:units_unverified")

    if _d(ev.get("event_date")) is None:
        reasons.append("C18:missing_or_invalid_effective_date")

    sha = str(ev.get("source_sha256") or "")
    if not SHA256_RE.match(sha):
        reasons.append("C19:missing_or_invalid_source_sha256")

    avail = _parse_ts(ev.get("available_at") or ev.get("published_at")
                      or ev.get("announced_at"))
    if avail is None:
        reasons.append("C19:missing_availability_timestamp")
    elif as_of is not None:
        cutoff = _parse_ts(as_of)
        if cutoff is not None and avail > cutoff:
            reasons.append("C19:availability_after_as_of")

    return (not reasons), reasons


def validate_as_of(as_of, today=None):
    """Reject unparseable or future as_of. Returns (date|None, error|None)."""
    if as_of in (None, ""):
        return None, None
    d = _d(as_of)
    if d is None:
        return None, "invalid_as_of"
    t = today or date.today()
    if d > t:
        return None, "as_of_in_future"
    return d, None


def authenticated_adjust(rows, events, as_of=None, today=None,
                         strict_pit=True):
    """Authenticate events, then backward-adjust.

    Returns (out_rows, report). Events failing authentication are listed
    in report['authentication_rejected'] and never applied. With
    strict_pit, rows whose trade_date > as_of are dropped from output.
    """
    d_asof, err = validate_as_of(as_of, today=today)
    if err:
        return [], {"error": err, "as_of": as_of, "admitted_records": 0}

    usable_events, rejected = [], []
    for e in events:
        ok, reasons = authenticate_event(e, as_of=d_asof.isoformat()
                                         if d_asof else None, today=today)
        if ok:
            usable_events.append(e)
        else:
            rejected.append({"symbol": e.get("symbol"),
                             "event_type": e.get("event_type"),
                             "event_date": e.get("event_date"),
                             "reasons": reasons})

    # backward_adjust applies only events with factor present; run it on
    # the authenticated subset. Map rejected events through as held.
    held = [dict(e, decision="HOLD:authentication_failed")
            for e in events if e.get("factor") is None]
    out, report = backward_adjust(rows, usable_events + held, as_of=as_of)
    report["authentication"] = {
        "as_of_validated": d_asof.isoformat() if d_asof else None,
        "events_authenticated": len(usable_events),
        "events_rejected": len(rejected),
        "rejected": rejected,
        "strict_pit": strict_pit,
    }
    if strict_pit and d_asof is not None:
        before = len(out)
        out = [r for r in out
               if _d(r.get("trade_date")) is None
               or _d(r.get("trade_date")) <= d_asof]
        report["pit_rows_dropped"] = before - len(out)
    report["admitted_records"] = 0
    return out, report


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--events", required=True,
                    help="JSON list of event dicts")
    ap.add_argument("--bars", help="CSV with symbol,trade_date,OHLC")
    ap.add_argument("--as-of", default=None)
    ap.add_argument("--no-strict-pit", action="store_true")
    args = ap.parse_args()

    events = json.loads(Path(args.events).read_text())
    if isinstance(events, dict):
        events = events.get("events", [])
    if not args.bars:
        ok = sum(1 for e in events
                 if authenticate_event(e)[0])
        print(json.dumps({"events": len(events), "authenticated": ok,
                          "admitted_records": 0}, indent=1))
        return 0
    import csv
    rows = list(csv.DictReader(open(args.bars, newline="",
                                    encoding="utf-8-sig")))
    out, report = authenticated_adjust(
        rows, events, as_of=args.as_of,
        strict_pit=not args.no_strict_pit)
    report["output_rows"] = len(out)
    print(json.dumps(report, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
