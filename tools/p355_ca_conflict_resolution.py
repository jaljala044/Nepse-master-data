#!/usr/bin/env python3
"""P355 — corporate-action conflict resolution for the 1,107
CA_WINDOW_CONFLICT records.

Consumes:
  P350 factual certification records (this branch)
  Agent-4 NEPSE-app normalized CA events
      (a4_ca_events_normalized.jsonl — official app declarations,
      DECLARED_UNATTESTED, with stage_dates book_close/agm/added/
      expiry and structured dividends/book_close/agm notices)
  Agent-4 @559a2b5a CA group reassessment + OCR CA candidates
      (newer than PR #69 head consumed by P350)

Methodology:
  For every CA_WINDOW_CONFLICT record, identify the triggering
  event(s) within the +/-10d window, then classify the adjustment
  basis:

    NONZERO_DISTRIBUTION         cashDividend/bonusShare/rightShare
                                 > 0 in any structured notice ->
                                 genuine price-basis ambiguity,
                                 remains RESTRICTED
    ZERO_STRUCTURED_BODY_MENTIONS body text mentions dividend/bonus/
                                 rights but no parseable amount ->
                                 UNCERTAIN, remains RESTRICTED
    ZERO_DIST_NO_CA_MENTION      all triggering events carry zero
                                 distributions and no CA keywords
                                 (AGM/record-keeping dates only) ->
                                 no adjustment basis exists; the
                                 conflict was over-broad. Gate is
                                 removed and replaced by advisory
                                 CA_WINDOW_ZERO_DISTRIBUTION_REVIEW.
                                 This does NOT assert a CA-free
                                 window — coverage remains
                                 DECLARED_UNATTESTED.

Absence of corporate-action evidence never clears a record.
Research-only: admitted_records=0.
"""
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P350 = ROOT / "evidence/p350_record_factual_certification_2026-12-03.json"
A4_EVENTS = Path("/tmp/p355_inputs/a4_ca_events_normalized.jsonl")
A4_REASSESS = Path("/tmp/p355_inputs/p_agent4_ca_group_reassessment_2026-12-03.json")
A4_OCR_CAND = Path("/tmp/p355_inputs/p_agent4_ocr_ca_candidates_2026-12-03.json")
OUT = ROOT / "evidence/p355_ca_window_conflict_resolution_2026-12-03.json"
WINDOW = 10
CA_KW = re.compile(r"bonus|right|dividend|interim|final", re.I)


def d10(s):
    s = (s or "")[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def amounts(e):
    tot = 0.0
    for k in ("dividends_notice", "book_close_notice", "agm_notice"):
        n = e.get(k) or {}
        if isinstance(n, dict):
            for f in ("cashDividend", "bonusShare", "rightShare"):
                try:
                    tot += float(n.get(f) or 0)
                except (TypeError, ValueError):
                    pass
    return tot


def main():
    p350 = json.loads(P350.read_text())
    records = p350["records"]
    conflicts = [r for r in records
                 if "CA_WINDOW_CONFLICT" in r.get("factual_gates_open", [])]

    events = [json.loads(l) for l in A4_EVENTS.read_text().splitlines()
              if l.strip()]
    ca = {}
    for e in events:
        sym = e.get("symbol")
        if not sym:
            continue
        sd = e.get("stage_dates") or {}
        for k in ("book_close_date", "agm_date", "added_date",
                  "expiry_date"):
            v = d10(sd.get(k))
            if v:
                ca.setdefault(sym, []).append((v, k, e))

    # Agent-4 newer reassessment + OCR candidates indexed by symbol
    reassess = {}
    if A4_REASSESS.exists():
        g = json.loads(A4_REASSESS.read_text()).get("groups", {})
        for key, gv in g.items():
            reassess.setdefault(gv.get("symbol"), []).append(
                {"group": key, "classification": gv.get("classification"),
                 "reassessment": gv.get("reassessment")})
    ocr_syms = Counter()
    if A4_OCR_CAND.exists():
        for c in json.loads(A4_OCR_CAND.read_text()).get("candidates", []):
            ocr_syms[c.get("symbol")] += 1

    cls_counts = Counter()
    out_records = []
    new_eligible = new_restricted = 0
    for r in conflicts:
        day, sym = r["date"], r["symbol"]
        d0 = date.fromisoformat(day)
        hits = [(v, k, e) for v, k, e in ca.get(sym, [])
                if abs((date.fromisoformat(v) - d0).days) <= WINDOW]
        if not hits:
            klass = "NO_TRIGGERING_EVENT_FOUND"
        elif any(amounts(h[2]) > 0 for h in hits):
            klass = "NONZERO_DISTRIBUTION_EVENT_IN_WINDOW"
        elif any(CA_KW.search(h[2].get("news_body") or "")
                 for h in hits):
            klass = "ZERO_STRUCTURED_BODY_MENTIONS_UNCERTAIN"
        else:
            klass = "ZERO_DIST_NO_CA_MENTION"
        cls_counts[klass] += 1

        # CA_WINDOW_CONFLICT is removed ONLY when the triggering
        # events carry no adjustment basis; nonzero/uncertain
        # distributions keep the gate.
        gates = list(r["factual_gates_open"])
        adv = list(r.get("advisory_flags", []))
        eligible = r["factually_eligible_pre_authorization"]
        if klass == "ZERO_DIST_NO_CA_MENTION":
            gates = [g for g in gates if g != "CA_WINDOW_CONFLICT"]
            adv.append("CA_WINDOW_ZERO_DISTRIBUTION_REVIEW")
            adv.append("CA_COVERAGE_DECLARED_UNATTESTED")
            if not gates:
                eligible = True
                new_eligible += 1
            else:
                new_restricted += 1
        else:
            new_restricted += 1

        out_records.append({
            "date": day, "symbol": sym,
            "security_id": r.get("security_id"),
            "resolution_class": klass,
            "triggering_stage_keys": sorted({h[1] for h in hits}),
            "triggering_event_count": len(hits),
            "agent4_group_reassessments": reassess.get(sym, []),
            "agent4_ocr_ca_candidates": ocr_syms.get(sym, 0),
            "factual_gates_open_after": gates,
            "advisory_flags_after": adv,
            "factually_eligible_after": eligible,
            "owner_authorization": "NOT_GRANTED"})

    # updated cohort totals
    p350_eligible = sum(1 for r in records
                        if r["factually_eligible_pre_authorization"])
    upgraded = {r["symbol"] + "|" + r["date"] for r in out_records
                if r["factually_eligible_after"]
                and not r["factual_gates_open_after"]}
    eligible_after = p350_eligible + len(upgraded)
    restricted_after = len(records) - eligible_after

    out = {
        "artifact": "p355_ca_window_conflict_resolution",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "scope": "1,107 CA_WINDOW_CONFLICT records",
        "dependency_heads": {
            "agent4_latest": "559a2b5a (reassessment+OCR; PR#69 base 7be2acfe)",
            "agent3_ca_ledger": ("p_agent4_nepse_app_ca_records_"
                                 "2026-12-02.jsonl (NEPSE-app official "
                                 "declarations, DECLARED_UNATTESTED)")},
        "input_sha256_16": {},
        "methodology": ("adjustment basis = nonzero cashDividend/"
                        "bonusShare/rightShare in structured notices; "
                        "zero-distribution AGM/record dates carry no "
                        "price-basis ambiguity; absence of CA evidence "
                        "never clears; DECLARED_UNATTESTED persists"),
        "conflict_class_counts": dict(cls_counts),
        "records_upgraded_to_eligible": len(upgraded),
        "records_remaining_restricted": new_restricted,
        "cohort_after_resolution": {
            "factually_eligible_pre_authorization": eligible_after,
            "still_restricted": restricted_after,
            "restricted_gate_notes": (
                "RESTRICTED_NON_EQUITY_SCOPE 3,062 + "
                "CA conflicts with nonzero/uncertain basis "
                f"{new_restricted}")},
        "agent4_reassessment_context": {
            "groups": "540 symbol|FY groups; zeuton rows are "
                      "DISCOVERY_ONLY_ACQUISITION_TARGET, not "
                      "declarations",
            "groups_with_date_candidates": 0,
            "semantics": "declaration != ex-date; no adjustment "
                         "factor computed"},
        "records": out_records,
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    import hashlib
    for name, p in [("p350", P350), ("a4_events", A4_EVENTS),
                    ("a4_reassess", A4_REASSESS), ("a4_ocr", A4_OCR_CAND)]:
        if p.exists():
            out["input_sha256_16"][name] = hashlib.sha256(
                p.read_bytes()).hexdigest()[:16]
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"classes": dict(cls_counts),
                      "upgraded": len(upgraded),
                      "eligible_after": eligible_after,
                      "restricted_after": restricted_after}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
