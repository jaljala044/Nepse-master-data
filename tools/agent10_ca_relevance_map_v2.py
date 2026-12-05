#!/usr/bin/env python3
"""Agent 10 — CA relevance map v2 for the 667 restricted records.

Joins, per restricted record (date, symbol, security_id):

  * Agent 1 p355 resolution classes (NONZERO_DISTRIBUTION_EVENT_IN_
    WINDOW / ZERO_STRUCTURED_BODY_MENTIONS_UNCERTAIN).
  * Agent 4 p355_resolution candidate_events (OCR-extracted notice
    events, UNVERIFIED_OCR_REVIEW).
  * Agent 10 merger-chain windows for restricted successor symbols
    (LSL, SMPDA): MOU/approval -> joint-operation date range.
  * NEPSE-app timeline events for the symbol with nonzero structured
    ratios (cashDividend/bonusShare/rightShare).

Output is research-only: nothing here clears a restriction.
Every record remains DECLARED_UNATTESTED / UNVERIFIED_OCR_REVIEW
unless a human verifies the underlying notice images.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WS = ROOT / "evidence" / "agent10_ca_workspace"
EVID = ROOT / "evidence"
STAMP = "2026-12-03"

# merger chains touching restricted successor symbols; windows are
# computed at runtime from the recovered chain dates (min/max AD)
MERGER_CHAINS = {"LSL": "LSL<-LBL", "SMPDA": "SMPDA<-SDLBSL"}
MERGER_NOTES = {
    "LSL": "LBL+SRBL merger; joint operation AD 2023-07-14",
    "SMPDA": "Sadhana-Sabaiko merger; joint operation "
             "~2024-07-14",
}


def main() -> int:
    p355 = json.loads((WS / "agent1_p355_ca_window_conflict_input.json")
                      .read_text())
    res = json.loads((WS / "p_agent4_p355_resolution_evidence"
                      "_2026-12-03.json").read_text())
    rec = json.loads((EVID / "agent10_ca_primary_recovery"
                      f"_{STAMP}.json").read_text())
    tl = json.loads((WS / "p_agent4_app_ca_event_timeline"
                     "_2026-12-03.json").read_text())

    # index resolution candidate events by (symbol,date)
    cand = {}
    for r in res["resolutions"]:
        cand[(r["symbol"], r["date"])] = r

    sym_events = tl.get("symbol_events", {})

    # AD windows per restricted merger successor from recovered chains
    windows = {}
    for sym, key in MERGER_CHAINS.items():
        ads = []
        for doc in rec["merger_chains"].get(key, []):
            for dt in doc["dates"]:
                if dt.get("ad"):
                    ads.append(dt["ad"])
        if ads:
            windows[sym] = {"chain": key,
                            "window_start_ad": min(ads),
                            "window_end_ad": max(ads),
                            "note": MERGER_NOTES[sym]}

    rows = []
    counts = {"records": 0, "with_candidate_events": 0,
              "merger_window_hits": 0, "nonzero_ratio_events": 0}
    for r in p355["records"]:
        if r.get("resolution_class") not in (
                "NONZERO_DISTRIBUTION_EVENT_IN_WINDOW",
                "ZERO_STRUCTURED_BODY_MENTIONS_UNCERTAIN"):
            continue
        counts["records"] += 1
        key = (r["symbol"], r["date"])
        cres = cand.get(key, {})
        ce = cres.get("candidate_events") or []
        if ce:
            counts["with_candidate_events"] += 1
        # merger window overlap in AD
        mw = windows.get(r["symbol"])
        merger_hit = bool(mw and mw["window_start_ad"] <= r["date"]
                          <= mw["window_end_ad"])
        if merger_hit:
            counts["merger_window_hits"] += 1
        # timeline events for symbol with nonzero ratios
        nz = []
        for e in sym_events.get(r["symbol"], {}).get("events", []):
            ratios = e.get("ratios") or {}
            if any(isinstance(v, (int, float)) and v
                   for v in ratios.values()):
                nz.append({"application_id": e.get("application_id"),
                           "kind": e.get("kind"),
                           "added_date": e.get("added_date"),
                           "expiry_date": e.get("expiry_date"),
                           "cashDividend": ratios.get("cashDividend"),
                           "bonusShare": ratios.get("bonusShare"),
                           "rightShare": ratios.get("rightShare")})
        if nz:
            counts["nonzero_ratio_events"] += 1
        rows.append({
            "date": r["date"], "symbol": r["symbol"],
            "security_id": r["security_id"],
            "resolution_class": r["resolution_class"],
            "candidate_event_count": len(ce),
            "candidate_capture_ids": ";".join(sorted(
                {c.get("capture_id", "") for c in ce})),
            "merger_window": mw["chain"] if mw else "",
            "merger_note": mw["note"] if mw else "",
            "nonzero_ratio_event_count": len(nz),
            "nonzero_ratio_events": json.dumps(nz[:10],
                                               ensure_ascii=False),
            "evidence_status": "DECLARED_UNATTESTED"
            if not ce else "CANDIDATE_EVENTS_EXTRACTED",
            "restriction_status": "REMAINS_RESTRICTED",
            "admitted_records": 0,
        })

    out = {
        "artifact": "agent10_ca667_relevance_map_v2",
        "generated": STAMP, "agent": 10,
        "task": "relevance map v2: p355 + merger chains + timeline",
        "inputs": {
            "agent1_p355": "agent1_p355_ca_window_conflict_input.json",
            "agent4_p355_resolution": "1099dab0",
            "agent4_timeline": "1099dab0",
            "agent10_merger_recovery": STAMP,
        },
        "counts": counts,
        "merger_windows": windows,
        "note": "No record is cleared; candidate events and merger "
                "windows are UNVERIFIED_OCR_REVIEW/DECLARED_UNATTESTED "
                "until human verification of notice images.",
        "rows": rows,
        "admitted_records": 0,
    }
    (EVID / f"agent10_ca667_relevance_map_v2_{STAMP}.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False))
    with open(EVID / f"agent10_ca667_relevance_map_v2_{STAMP}.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"counts": counts}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
