#!/usr/bin/env python3
"""P339 — final recovered-record certification handoff.

Separates PRODUCER-SIDE review readiness (P334 inventories) from
COMPLETE ADMISSION READINESS by applying the actual dependency
restrictions published by Agents 3/4/5/7/8/10:

  Agent-3 lifecycle      -> equity_lifecycle_coverage_*: all equities
                            HOLD_LIFECYCLE_UNVERIFIED -> gate open
  Agent-4 CA clearance   -> corporate_actions.csv covers 3 records;
                            coverage is partial -> gate open for all
  Agent-5 txn dedup      -> contractId dedup provisional -> tape-derived
                            fields not admission-ready (official rows
                            unaffected)
  Agent-7 conflict       -> CONFLICT_QUARANTINE records stay quarantined
  Agent-8 canonical      -> no release-gate approval consumed -> 0 admitted
  Agent-10 corrections   -> no correction feed consumed -> gate open

Counts are recomputed, not preserved. Research-only:
admitted_records=0.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P334 = ROOT / "evidence/p334_recovered_eligibility_2026-12-03.json"
LIFECYCLE = ROOT / "evidence/equity_lifecycle_coverage_281_2026-11-28.csv"
CA_CSV = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
              "md-agent8-release/releases/generations/"
              "rel-2026-12-02n/datasets/corporate_actions/"
              "corporate_actions.csv")


def main():
    p334 = json.loads(P334.read_text())
    # dependency evidence actually available
    lifecycle_verified = set()
    if LIFECYCLE.exists():
        import csv
        with open(LIFECYCLE, newline="") as f:
            for r in csv.DictReader(f):
                if "VERIFIED" in (r.get("admission_status") or "") \
                        and "UNVERIFIED" not in \
                        (r.get("admission_status") or ""):
                    lifecycle_verified.add(r["symbol"])
    ca_symbols = set()
    if CA_CSV.exists():
        import csv
        with open(CA_CSV, newline="") as f:
            for r in csv.DictReader(f):
                ca_symbols.add(r["symbol"])

    out = {"artifact": "p339_admission_readiness_reassessment",
           "generated": "2026-12-03", "admitted_records": 0,
           "producer_inventory_source":
               "p334_recovered_eligibility_2026-12-03.json",
           "dependency_gates": {
               "agent3_lifecycle": {
                   "verified_symbols": len(lifecycle_verified),
                   "status": "OPEN — equities HOLD_LIFECYCLE_UNVERIFIED"},
               "agent4_corporate_action": {
                   "covered_symbols": len(ca_symbols),
                   "status": "OPEN — CA coverage partial (3 records)"},
               "agent5_txn_dedup": {
                   "status": "OPEN — contractId dedup provisional"},
               "agent7_conflict_isolation": {
                   "status": "APPLIED — quarantine preserved"},
               "agent8_canonical_certification": {
                   "status": "OPEN — no release-gate approval consumed"},
               "agent10_corrections": {
                   "status": "OPEN — no correction feed consumed"}},
           "records": []}
    counts = {}
    admission_ready = 0
    for r in p334["records"]:
        sym = r["symbol"]
        gates = []
        inv = r["inventory"]
        if inv == "REVIEW_READY":
            gates.append("AGENT3_LIFECYCLE_VERIFICATION")
            if sym not in ca_symbols:
                gates.append("AGENT4_CA_CLEARANCE_OR_COVERAGE")
            gates.append("AGENT8_CANONICAL_CERTIFICATION")
            gates.append("AGENT10_CORRECTION_REVIEW")
            if "independent_corroboration=ABSENT" in r["reasons"]:
                gates.append("INDEPENDENT_TAPE_CORROBORATION")
        else:
            gates.append(f"PRODUCER_RESTRICTION:{inv}")
        rec = dict(r)
        rec["admission_gates_open"] = gates
        rec["admission_ready"] = not gates
        if rec["admission_ready"]:
            admission_ready += 1
        key = f"{inv}|admission_ready={rec['admission_ready']}"
        counts[key] = counts.get(key, 0) + 1
        out["records"].append(rec)
    out["totals"] = {
        "official_records": len(out["records"]),
        "producer_review_ready": p334["totals"]["by_inventory"]
        .get("REVIEW_READY", 0),
        "fully_admission_ready_now": admission_ready,
        "by_inventory_x_admission": counts,
        "note": ("producer-side REVIEW_READY != admission-ready; "
                 "all dependency gates remain open — counts recomputed "
                 "from actual published evidence, not preserved")}
    Path("evidence/p339_admission_readiness_2026-12-03.json"
         ).write_text(json.dumps(out, indent=1))
    print(json.dumps(out["totals"], indent=1)[:2000])


if __name__ == "__main__":
    sys.exit(main())
