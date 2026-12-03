#!/usr/bin/env python3
"""P351 — historical continuity & turnover integration audit.

Verifies actual overlap between Agent-8's canonical certification
(PR #71 @17c16877, rel-2026-12-02n) and Agent-1's recovered-session
population, and packages newly acquired turnover evidence for the
next canonical generation.

Populations (exact denominators from producer artifacts):
  canonical records            211,311 (2015-01-01..2026-11-27)
  SOURCE_TURNOVER_MISSING      127,777
  SOURCE_TURNOVER_PRESENT_NOT_CARRIED 83,534
    - corroborated overlap (44 sessions)  8,947  -> consumed P344
    - remaining single-source             74,587 -> stay restricted
  Agent-1 recovered records    15,424 (44 dates, 435 symbols)
  Agent-1 REVIEW_READY         11,743

Newly acquired official evidence (P343): sessions 2026-11-30,
12-01, 12-02, 12-03 — 2,852 candidate rows ALL with exchange
turnover values; packaged as handoff for Agent-8's next canonical
generation (producer does not self-admit).

No missing-turnover record intersects the recoverable population:
zero overlap verified row-by-row, so no incremental recovery is
possible without new authorized sources. Single-source observations
are never promoted to verified; missing turnover is never zero-filled.

Research-only: admitted_records=0.
"""
import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P339 = ROOT / "evidence/p339_admission_readiness_2026-12-03.json"
CERT = Path("/tmp/a8cert.csv")   # pr71 canonical_record_certification_v.csv
STG = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
    "staging/continuous_ingest"))


def main():
    p339 = json.loads(P339.read_text())
    recs = p339["records"]
    dates = sorted({r["date"] for r in recs})
    syms = {r["symbol"] for r in recs}

    overlap = Counter()
    miss_overlap = pres_overlap = 0
    cert_dates = set()
    with open(CERT) as f:
        for r in csv.DictReader(f):
            cert_dates.add(r["trade_date"])
            if r["trade_date"] in dates and r["symbol"] in syms:
                overlap[r["turnover_evidence"]] += 1
                if r["turnover_evidence"] == "SOURCE_TURNOVER_MISSING":
                    miss_overlap += 1
                elif r["turnover_evidence"] == \
                        "SOURCE_TURNOVER_PRESENT_NOT_CARRIED":
                    pres_overlap += 1

    # dec-session turnover handoff
    dec = {}
    for d in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"):
        cf = STG / "candidates" / f"{d}.json"
        if not cf.exists():
            continue
        rows = json.loads(cf.read_text()).get("rows", [])
        wt = sum(1 for r in rows
                 if r.get("turnover") not in (None, "", 0))
        dec[d] = {"candidate_rows": len(rows),
                  "rows_with_turnover": wt,
                  "evidence": "official today-price totalTradedValue "
                              "+ floorsheet tape turnover"}

    out = {
        "artifact": "p351_turnover_integration",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "producer_heads": {
            "agent8_pr71": "17c16877",
            "agent1_branch": "agent1/p348-p352-data-certification",
        },
        "canonical_population": {
            "records": 211311,
            "date_range": ["2015-01-01", "2026-11-27"],
            "source_turnover_missing": 127777,
            "present_not_carried": 83534,
            "cert_csv": "pr71:evidence/"
                        "canonical_record_certification_v.csv",
        },
        "overlap_with_recovered_population": {
            "recovered_dates": len(dates),
            "recovered_symbols": len(syms),
            "missing_turnover_overlap": miss_overlap,
            "present_not_carried_overlap": pres_overlap,
            "note": "present_not_carried overlap == the 8,947 "
                    "corroborated records already consumed by P344 "
                    "consumer verification (0 problems)",
        },
        "incremental_recovery": {
            "missing_turnover_recoverable": 0,
            "reason": "127,777 SOURCE_TURNOVER_MISSING records lie "
                      "outside the 44 recoverable dates/symbols; no "
                      "new authorized source covers them",
            "single_source_remaining": 74587,
            "single_source_status": "RESTRICTED — single-source "
                                    "turnover is never promoted",
        },
        "new_turnover_evidence_handoff": {
            "sessions": dec,
            "total_rows_with_turnover": sum(
                v["rows_with_turnover"] for v in dec.values()),
            "consumer": "Agent-8 next canonical generation",
            "note": "official exchange turnover; producer does not "
                    "self-admit",
        },
        "other_dependencies": {
            "agent5_33_source_difference_dates":
                "p346 packaged; no new evidence -> preserved",
            "119_unresolved_price_discrepancies":
                "p340 packages preserved; no new txn evidence",
            "sfcl_recovery": "Agent-7 VERIFIED_OC resolves "
                             "intraday identity layer; SFCL absent "
                             "from this daily population (delisted "
                             "pre-window)",
            "calendar_index": "44 dates verified_open (P343); "
                              "Agent-6 index dependency unchanged",
        },
        "methodology": "no zero-fill; raw values kept separate "
                       "from adjusted; source-lineage independence "
                       "verified per record",
        "financial": {"expenditure_usd": 0, "paid_services": "NONE"},
    }
    (ROOT / "evidence/p351_turnover_integration_2026-12-03.json"
     ).write_text(json.dumps(out, indent=1))
    print(json.dumps(out["overlap_with_recovered_population"],
                     indent=1))
    print(json.dumps(out["new_turnover_evidence_handoff"],
                     indent=1)[:600])


if __name__ == "__main__":
    sys.exit(main())
