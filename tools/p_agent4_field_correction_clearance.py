#!/usr/bin/env python3
"""Agent-4 T07 — field-level CA-basis clearance for P318 rejections.

Consumes Agent-1's p318_rejected_field_requests (8,141 fields,
CA_BASIS_UNRESOLVED) and emits a per-field decision distinguishing:

  RAW_COMPARABLE_NO_CA_IN_WINDOW — no bonus/rights/cash-dividend event
      for the symbol whose fiscal-year window covers the request date
      (+/-1 FY margin). Raw-vs-raw field comparability is supported;
      adjusted-series eligibility is NOT implied (no verified ex-dates).
  CA_EVENT_WINDOW_UNVERIFIED    — a CA event exists for the symbol in the
      FY window but has no verified effective/ex date -> stays HOLD.
  CA_EVENT_WINDOW_VERIFIED      — event with verified effective date in
      window (none expected currently; reserved).
  NO_CA_COVERAGE                — symbol outside acquisition cohort.

FY mapping (approximate, boundary-safe): BS FY = AD+57 for Aug-Dec,
AD+56 for Jan-Jul; boundary months Jul/Apr emit both candidate FYs and
the record is flagged fy_boundary=True (conservative: treated as
in-window if EITHER candidate FY has an event).
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
INP = EV / "p_agent4_june26_inputs" / \
    "p318_rejected_field_requests_2026-12-02.json"
CONSOL = EV / "p_agent4_ca_consolidated_events_2026-12-02.json"
NORM = EV / "p_agent4_ca_events_normalized_2026-12-02.jsonl"
OUT = EV / "p_agent4_field_correction_clearance_2026-12-02.json"


def bs_fy_candidates(iso_date):
    """Return (set_of_BS_fy_strings, boundary_flag)."""
    y, m, _ = map(int, iso_date.split("-"))
    if m >= 8:
        return {f"{y + 57}-{y + 58}"}, False
    if m <= 6:
        return {f"{y + 56}-{y + 57}"}, False
    # July or April boundary months -> both candidates
    if m == 7:
        return {f"{y + 56}-{y + 57}", f"{y + 57}-{y + 58}"}, True
    return {f"{y + 55}-{y + 56}", f"{y + 56}-{y + 57}"}, True


def fy_neighbors(fy):
    """fy '2078-2079' -> {'2077-2078','2078-2079','2079-2080'}."""
    a, b = fy.split("-")
    a, b = int(a), int(b)
    return {f"{a-1}-{b-1}", fy, f"{a+1}-{b+1}"}


def main():
    rej = json.loads(INP.read_text())["rejections"]

    # symbol -> set of FYs (BS) with bonus/rights events, plus whether any
    # event in those FYs has a verified effective date (none currently —
    # all DECLARED_UNATTESTED).
    events_by_sym = defaultdict(list)
    cons = json.loads(CONSOL.read_text())["events"]
    for kind in ("bonus_share", "rights_issue", "cash_dividend"):
        for e in cons.get(kind, []):
            events_by_sym[e["symbol"]].append(
                {"kind": kind, "fy": e.get("fy"), "added_date":
                 e.get("added_date"),
                 "verified_exdate": e.get("ex_date_verified")})
    # AGM book closures have real dates; include as FY-window events
    for e in cons.get("agm_book_closure", []):
        bd = e.get("book_close_date") or ""
        if bd:
            y, m, _ = map(int, bd.split("-"))
            fy = f"{y+57}-{y+58}" if m >= 7 else f"{y+56}-{y+57}"
            events_by_sym[e["symbol"]].append(
                {"kind": "agm_book_closure", "fy": fy,
                 "date": bd, "verified_exdate": False})

    # acquisition coverage = symbols present in normalized records
    covered = set()
    if NORM.exists():
        for line in open(NORM):
            try:
                covered.add(json.loads(line).get("symbol"))
            except json.JSONDecodeError:
                pass

    results = []
    counts = Counter()
    sym_counts = Counter()
    for r in rej:
        gk = r["gap_key"]
        iso, sym = gk.split(":", 1)
        fys, boundary = bs_fy_candidates(iso)
        window = set()
        for fy in fys:
            window |= fy_neighbors(fy)
        evs = events_by_sym.get(sym, [])
        in_window = [e for e in evs if e.get("fy") in window]
        verified = [e for e in in_window if e.get("verified_exdate")]

        if sym not in covered:
            dec = "NO_CA_COVERAGE"
        elif verified:
            dec = "CA_EVENT_WINDOW_VERIFIED"
        elif in_window:
            dec = "CA_EVENT_WINDOW_UNVERIFIED"
        else:
            dec = "RAW_COMPARABLE_NO_CA_IN_WINDOW"
        counts[dec] += 1
        sym_counts[(sym, dec)] += 1
        results.append({
            "gap_key": gk, "field": r["field"], "decision": dec,
            "fy_candidates": sorted(fys), "fy_boundary": boundary,
            "ca_events_in_window": len(in_window),
            "semantics": ("raw-vs-raw field comparability only; "
                          "adjusted-series eligibility requires verified "
                          "effective dates and authenticated events"),
        })

    out = {
        "artifact": "p_agent4_field_correction_clearance",
        "generated": "2026-12-02", "agent": 4, "task": "T07",
        "input": {"path": str(INP.relative_to(ROOT)),
                  "rejections": len(rej)},
        "field_decision_counts": dict(counts),
        "symbols_affected": len({r['gap_key'].split(':',1)[1]
                                 for r in rej}),
        "top_symbols": sym_counts.most_common(20),
        "note": ("RAW_COMPARABLE decisions clear raw-vs-raw comparability "
                 "ONLY; they do not certify adjusted-series eligibility. "
                 "Agent-5 transaction restrictions and Agent-7 chronology "
                 "restrictions are untouched."),
        "results": results,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({"counts": dict(counts),
                      "symbols": out["symbols_affected"],
                      "out": str(OUT)}, indent=1))


if __name__ == "__main__":
    main()
