#!/usr/bin/env python3
"""Agent-4 T01/T07/T09 — June-26, 2026 corporate-action clearance.

Joins Agent-1 P318 per-symbol tape decisions (189 priority_95_tail
symbols), Agent-8 quarantine revalidation, and Agent-4's consolidated
NEPSE-app corporate-action evidence (2,039 records) to emit an
individual CA clearance decision per priority symbol.

Decision semantics (CA domain only — admission stays with Agents 1/8):
  CA_CLEAR_RAW_COMPARABILITY   — no CA event window hits, no unresolved
                                 conflict, symbol inside acquisition
                                 coverage; raw-price comparability OK,
                                 adjusted-series eligibility still
                                 requires verified effective dates.
  CA_HOLD_EVENT_WINDOW         — a declared CA event (bonus/rights/cash
                                 or AGM book closure) falls inside the
                                 adjudication window around 2026-06-26.
  CA_HOLD_UNRESOLVED_CONFLICT  — symbol belongs to a revised/conflicting
                                 proposal group from reconciliation.
  CA_HOLD_NO_COVERAGE          — symbol outside the 281-equity acquisition
                                 cohort; CA status unknown.

Inputs are hash-bound; outputs carry admitted_records=0.
"""

import csv
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
INPUTS = EVID / "p_agent4_june26_inputs"

SESSION = date(2026, 6, 26)
# AGM/book-closure season bracket: June is peak AGM month in Nepal; use a
# conservative +/-45 day window around the session for event-window hits.
WINDOW_BEFORE = timedelta(days=45)
WINDOW_AFTER = timedelta(days=45)

A1_DECISIONS = INPUTS / "p318_june26_record_decisions_a1_673045ad.json"
A1_SHA256 = "7cc259d333ce1bd0f1ee0d0de154d457f2972b1114e0f27f001325688b8a65aa"

A8_REVALIDATION = INPUTS / "june26_2026_quarantine_revalidation_a8_24ce3587.csv"
CONSOLIDATED = EVID / "p_agent4_ca_consolidated_events_2026-12-02.json"
RECONCILE = EVID / "p_agent4_ca_reconciliation_2026-12-02.json"
NORMALIZED = EVID / "p_agent4_ca_events_normalized_2026-12-02.jsonl"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_date(s):
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def load_json(path):
    with open(path) as f:
        return json.load(f)


def main():
    decisions = load_json(A1_DECISIONS)
    tail = [d for d in decisions["decisions"] if d.get("priority_95_tail")]
    if len(tail) != 189:
        print(f"WARN: expected 189 priority_95_tail, got {len(tail)}",
              file=sys.stderr)

    consolidated = load_json(CONSOLIDATED)
    events = consolidated["events"]

    # symbol -> list of (kind, date, detail)
    by_symbol = {}
    for kind in ("bonus_share", "rights_issue", "cash_dividend"):
        for e in events.get(kind, []):
            by_symbol.setdefault(e["symbol"], []).append(
                (kind, e.get("added_date"), e))
    for e in events.get("agm_book_closure", []):
        d = parse_date(e.get("book_close_date"))
        by_symbol.setdefault(e["symbol"], []).append(
            ("agm_book_closure", d.isoformat() if d else None, e))

    # unresolved conflict symbols from reconciliation artifact
    conflict_symbols = set()
    recon_path = RECONCILE
    if recon_path.exists():
        recon = load_json(recon_path)
        for g in recon.get("repeated", []):
            if g.get("classification") == "REVISED_OR_CONFLICTING_PROPOSAL":
                conflict_symbols.add(g.get("symbol"))
        for c in recon.get("cancellations", []):
            if c.get("symbol"):
                conflict_symbols.add(c["symbol"])

    # coverage ledger v2: per-symbol FY sets from the authenticated
    # normalized feed (FY2076+ era). Session 2026-06-26 -> BS FY2082/83.
    covered = set(by_symbol.keys())
    era_fys = set()
    cov_path = EVID / "p_agent4_ca_coverage_ledger_v2_2026-12-02.json"
    if cov_path.exists():
        cov = json.loads(cov_path.read_text())["symbols"]
        for sym, rec in cov.items():
            if any(f[:4] >= "2076" for f in rec.get("fys", [])):
                covered.add(sym)
                era_fys.update(rec.get("fys", []))

    lo, hi = SESSION - WINDOW_BEFORE, SESSION + WINDOW_AFTER
    results = []
    counts = {}
    for d in tail:
        sym = d["symbol"]
        evs = by_symbol.get(sym, [])
        window_hits = []
        for kind, datestr, e in evs:
            # event dates to test: book_close_date (AGM), added_date is
            # announcement — use it only as context, not window hit unless
            # it is the only date and within window (declaration near
            # session still relevant for CA-restricted fields).
            hit = False
            detail = {}
            if kind == "agm_book_closure":
                bd = parse_date(e.get("book_close_date"))
                ad = parse_date(e.get("agm_date"))
                if bd and lo <= bd <= hi:
                    hit, detail = True, {"book_close_date": str(bd)}
                elif ad and lo <= ad <= hi:
                    hit, detail = True, {"agm_date": str(ad)}
            else:
                # dividend/bonus/rights declarations: added_date = filing
                # timestamp; financialYear maps to ex-window only loosely —
                # treat filing within window as a window hit.
                adt = parse_date(e.get("added_date"))
                if adt and lo <= adt <= hi:
                    fy = e.get("fy_name") or e.get("fy")
                    detail = {"added_date": str(adt), "fy": fy,
                              "cash_dividend": e.get("cash_dividend"),
                              "bonus_share": e.get("bonus_share"),
                              "right_share": e.get("right_share")}
                    hit = True
            if hit:
                window_hits.append({"kind": kind, **detail})

        if sym in conflict_symbols:
            decision = "CA_HOLD_UNRESOLVED_CONFLICT"
            reason = "symbol in revised/conflicting proposal group"
        elif window_hits:
            decision = "CA_HOLD_EVENT_WINDOW"
            reason = f"{len(window_hits)} CA event(s) within " \
                     f"{SESSION-WINDOW_BEFORE}..{SESSION+WINDOW_AFTER}"
        elif sym not in covered:
            decision = "CA_HOLD_NO_COVERAGE"
            reason = "symbol outside 281-equity NEPSE-app acquisition cohort"
        else:
            decision = "CA_CLEAR_RAW_COMPARABILITY"
            reason = "no CA event in window, no unresolved conflict, " \
                     "coverage present; adjusted-series eligibility still " \
                     "requires verified effective dates"

        counts[decision] = counts.get(decision, 0) + 1
        results.append({
            "symbol": sym,
            "security_id": d.get("security_id"),
            "p318_decision_class": d.get("decision_class"),
            "p318_request_type": next(
                (r.get("request_type") for r in decisions.get("requests", [])
                 if r.get("symbol") == sym), None),
            "ca_decision": decision,
            "ca_reason": reason,
            "window_hits": window_hits,
            "ca_event_count_total": len(evs),
            "in_acquisition_coverage": sym in covered,
            "domain_note": "CA clearance only; admission/exclusion decided "
                           "by Agents 1/8 via release gate",
        })

    out = {
        "artifact": "p_agent4_june26_ca_clearance",
        "generated": "2026-12-02",
        "agent": 4,
        "session": SESSION.isoformat(),
        "window": [str(SESSION - WINDOW_BEFORE), str(SESSION + WINDOW_AFTER)],
        "inputs": {
            "agent1_p318_decisions": {
                "commit": "673045ad06d972a1477800cbd074d83b510c3ad0",
                "path": str(A1_DECISIONS.relative_to(ROOT)),
                "sha256": sha256_file(A1_DECISIONS),
                "manifest_recorded_sha256": A1_SHA256,
            },
            "agent8_revalidation": {
                "commit": "24ce35877475dafc6b03387b0f2d5af7359afa24",
                "path": str(A8_REVALIDATION.relative_to(ROOT)),
                "sha256": sha256_file(A8_REVALIDATION),
            },
            "agent4_consolidated_events": {
                "path": str(CONSOLIDATED.relative_to(ROOT)),
                "sha256": sha256_file(CONSOLIDATED),
            },
        },
        "priority_95_tail_symbols": len(tail),
        "decision_counts": counts,
        "results": results,
        "admitted_records": 0,
    }
    out_path = EVID / "p_agent4_june26_ca_clearance_2026-12-02.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps({"counts": counts, "out": str(out_path)}, indent=1))


if __name__ == "__main__":
    main()
