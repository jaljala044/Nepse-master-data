#!/usr/bin/env python3
"""Agent-4 round-4 T02 — field-level CA-basis clearance v2 (C30–C34).

Consumes Agent-1's p318_rejected_field_requests (8,141 fields,
CA_BASIS_UNRESOLVED). v2 changes vs round 3:

  * INPUT HASH ENFORCEMENT — expected sha256 of the rejection file is
    embedded; processing ABORTS on mismatch (acceptance case C).
  * SECURITY-PERIOD COVERAGE — per-symbol evidence coverage span
    (min/max record dates) is computed; a request date outside the
    covered period yields NO_CA_COVERAGE_FOR_PERIOD — historical CA
    absence is NEVER inferred from recent symbol presence (case A).
  * VERIFIED DATE PROXIMITY — an event is relevant when its FY window
    matches OR its verified dates (agm_date/book_close_date) fall
    within +/-PROXIMITY_DAYS of the request date — events outside a
    narrow declaration window but near the disputed date stay in
    scope (case B).
  * FY mapping remains approximate at BS boundaries (documented);
    verified event dates provide the authoritative anchors.
  * AGM-approved declarations without effective dates stay
    CA_EVENT_WINDOW_UNVERIFIED — approval != effective date (case D).

Decisions:
  RAW_COMPARABLE_NO_CA_IN_WINDOW  — coverage present for the period,
      no CA event in window; raw-vs-raw comparability only.
  CA_EVENT_WINDOW_UNVERIFIED      — CA event in window, no verified
      effective/ex date -> HOLD.
  CA_EVENT_WINDOW_VERIFIED        — verified effective date in window.
  NO_CA_COVERAGE                   — symbol never acquired.
  NO_CA_COVERAGE_FOR_PERIOD        — symbol covered but request date
      outside evidence span.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
INP = EV / "p_agent4_june26_inputs" / \
    "p318_rejected_field_requests_2026-12-02.json"
CONSOL = EV / "p_agent4_ca_consolidated_events_2026-12-02.json"
OUT = EV / "p_agent4_field_correction_clearance_v4_2026-12-02.json"

EXPECTED_INPUT_SHA256 = \
    "0913a0af571f678a7f1455e61f555d4bdec866719ba4017d3f33fa4509947e8a"
EXPECTED_CONSOL_SHA256 = \
    "6bd0e03280bf85bbfd10df63870f631cab06d17045e132f62978e60b13ba129b"
COV = EV / "p_agent4_ca_coverage_ledger_v2_2026-12-02.json"
NORM = EV / "p_agent4_ca_events_normalized_2026-12-02.jsonl"
EXPECTED_COV_SHA256 = \
    "08fa4bb93fc2c04e453bd99b9d12b8d469b892d1235b3d2c334f8a4943561dd6"
EXPECTED_NORM_SHA256 = \
    "0e8140e92e81af5642a4c4093268f46d433375117cf7e6761a8523016053fbcd"
COVERAGE_ERA_MIN_FY = "2076"  # app feed effectively covers FY2076+
PROXIMITY_DAYS = 200
COVERAGE_MARGIN_DAYS = 400


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def bs_fy_candidates(iso_date):
    y, m, _ = map(int, iso_date.split("-"))
    if m >= 8:
        return {f"{y + 57}-{y + 58}"}, False
    if m <= 6:
        return {f"{y + 56}-{y + 57}"}, False
    if m == 7:
        return {f"{y + 56}-{y + 57}", f"{y + 57}-{y + 58}"}, True
    return {f"{y + 55}-{y + 56}", f"{y + 56}-{y + 57}"}, True


def fy_neighbors(fy):
    a, b = fy.split("-")
    a, b = int(a), int(b)
    return {f"{a-1}-{b-1}", fy, f"{a+1}-{b+1}"}


def main():
    # C: hash enforcement — abort before processing on mismatch
    actual_in = sha256_file(INP)
    actual_co = sha256_file(CONSOL)
    if actual_in != EXPECTED_INPUT_SHA256:
        print(json.dumps({"error": "input_hash_mismatch",
                          "expected": EXPECTED_INPUT_SHA256,
                          "actual": actual_in}), file=sys.stderr)
        return 2
    if actual_co != EXPECTED_CONSOL_SHA256:
        print(json.dumps({"error": "consolidated_hash_mismatch",
                          "expected": EXPECTED_CONSOL_SHA256,
                          "actual": actual_co}), file=sys.stderr)
        return 2
    for path, want, tag in ((COV, EXPECTED_COV_SHA256, "coverage_ledger"),
                            (NORM, EXPECTED_NORM_SHA256, "normalized")):
        act = sha256_file(path)
        if act != want:
            print(json.dumps({"error": f"{tag}_hash_mismatch",
                              "expected": want, "actual": act}),
                  file=sys.stderr)
            return 2

    rej = json.loads(INP.read_text())["rejections"]
    cons = json.loads(CONSOL.read_text())["events"]
    coverage = json.loads(COV.read_text())["symbols"]

    # symbol -> events with FY + verified dates
    events_by_sym = defaultdict(list)
    for kind in ("bonus_share", "rights_issue", "cash_dividend"):
        for e in cons.get(kind, []):
            events_by_sym[e["symbol"]].append(
                {"kind": kind, "fy": e.get("fy"),
                 "dates": [parse_d(e.get("added_date"))],
                 "verified_exdate": False})
    for e in cons.get("agm_book_closure", []):
        bd, ad = parse_d(e.get("book_close_date")), \
            parse_d(e.get("agm_date"))
        y = (bd or ad)
        fy = None
        if y:
            fy = f"{y.year+57}-{y.year+58}" if y.month >= 7 \
                else f"{y.year+56}-{y.year+57}"
        events_by_sym[e["symbol"]].append(
            {"kind": "agm_book_closure", "fy": fy,
             "dates": [d for d in (bd, ad) if d],
             "verified_exdate": False})

    results = []
    counts = Counter()
    for r in rej:
        gk = r["gap_key"]
        iso, sym = gk.split(":", 1)
        req = parse_d(iso)
        fys, boundary = bs_fy_candidates(iso)
        window = set()
        for fy in fys:
            window |= fy_neighbors(fy)

        cov = coverage.get(sym)
        sym_fys = set(cov.get("fys", [])) if cov else set()
        era_min = COVERAGE_ERA_MIN_FY
        # C30-C34 v4: coverage is per-FY, never span-inferred; the app
        # feed effectively covers FY2076+ — earlier periods are
        # NO_CA_COVERAGE_FOR_PERIOD regardless of symbol presence.
        # Missing disclosures are UNKNOWN, not absence: a request FY
        # inside the covered era but absent from the symbol's FY set
        # is UNRESOLVED_COVERAGE_FOR_PERIOD, never auto-clearance.
        request_in_era = any(f[:4] >= era_min for f in window)
        era_fys = {f for f in sym_fys if f[:4] >= era_min}
        symbol_has_era = bool(era_fys)
        window_era_fys = {f for f in window if f[:4] >= era_min}
        period_covered = bool(window_era_fys & era_fys)
        in_span_gap = bool(
            window_era_fys and era_fys
            and min(f[:4] for f in window_era_fys)
                >= min(f[:4] for f in era_fys)
            and max(f[:4] for f in window_era_fys)
                <= max(f[:4] for f in era_fys))
        if cov is None:
            dec = "NO_CA_COVERAGE"
        elif not request_in_era or not symbol_has_era \
                or not period_covered and not in_span_gap:
            dec = "NO_CA_COVERAGE_FOR_PERIOD"
        elif not period_covered and in_span_gap:
            # FY2076 & FY2083 covered, FY2080 missing -> unknown, not
            # absence of corporate actions (acceptance case B)
            dec = "UNRESOLVED_COVERAGE_FOR_PERIOD"
        else:
            prox = timedelta(days=PROXIMITY_DAYS)
            in_window = []
            for e in events_by_sym.get(sym, []):
                fy_hit = e.get("fy") in window
                date_hit = any(
                    abs((d - req).days) <= PROXIMITY_DAYS
                    for d in e["dates"] if d and req)
                if fy_hit or date_hit:
                    in_window.append(e)
            verified = [e for e in in_window
                        if e.get("verified_exdate")]
            if verified:
                dec = "CA_EVENT_WINDOW_VERIFIED"
            elif in_window:
                dec = "CA_EVENT_WINDOW_UNVERIFIED"
            else:
                dec = "RAW_COMPARABLE_NO_CA_IN_WINDOW"
        counts[dec] += 1
        results.append({
            "gap_key": gk, "field": r["field"], "decision": dec,
            "fy_candidates": sorted(fys), "fy_boundary": boundary,
            "coverage": ({"start": cov["coverage_start"],
                          "end": cov["coverage_end"],
                          "n_records": cov["n_records"]}
                         if cov else None),
            "semantics": "raw-vs-raw comparability only; adjusted-series "
                         "eligibility requires C26-C29 authenticated "
                         "events with verified effective dates",
        })

    out = {
        "artifact": "p_agent4_field_correction_clearance_v4",
        "generated": "2026-12-02", "agent": 4, "task": "T02/C30-C34",
        "supersedes": ["p_agent4_field_correction_clearance_2026-12-02.json","p_agent4_field_correction_clearance_v2_2026-12-02.json","p_agent4_field_correction_clearance_v3_2026-12-02.json"],
        "input_hash_enforced": {
            "rejections_sha256": actual_in,
            "consolidated_sha256": actual_co,
            "coverage_ledger_sha256": EXPECTED_COV_SHA256,
            "normalized_sha256": EXPECTED_NORM_SHA256},
        "field_decision_counts": dict(counts),
        "symbols_affected": len({r['gap_key'].split(':', 1)[1]
                                 for r in rej}),
        "note": ("v2 adds per-period coverage gates and verified-date "
                 "proximity; counts differ from v1 intentionally. "
                 "RAW_COMPARABLE = raw-vs-raw only; A5/A7 restrictions "
                 "untouched."),
        "results": results,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({"counts": dict(counts),
                      "symbols": out["symbols_affected"],
                      "out": str(OUT)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
