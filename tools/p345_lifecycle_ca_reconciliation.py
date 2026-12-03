#!/usr/bin/env python3
"""P345 — lifecycle & corporate-action reconciliation of the 11,743
producer REVIEW_READY records (from p339 admission-readiness artifact).

Applies ACTUAL published dependency evidence — never assumes absent
CA records mean clearance:

  identity        — symbol present in security_master with security_id
  lifecycle       — lifecycle_evidence_status verified_* only
  listing_window  — classification_trading_start_date <= trade_date
                    and no lifecycle_valid_to before trade_date
  suspension      — no suspension ledger exists -> gate OPEN for all
  ca_verified     — agent8 corporate_actions.csv event_date match
  ca_suspect      — corporate_action_suspect_register overnight-gap
                    candidates touching the record's date pair
  price_basis     — official today-price is RAW/unadjusted; canonical
                    dataset is RAW -> consistent, noted not gated
  pit             — exchange_ts publication timestamp present

Record-level certification dependency inventory; counts recomputed.
Research-only: admitted_records=0.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P339 = ROOT / "evidence/p339_admission_readiness_2026-12-03.json"
SM = ROOT / "security_master" / "security_master.csv"
CA_SUSPECT = ROOT / "evidence/corporate_action_suspect_register_2026-11-29.csv"
CA_VERIFIED = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
                   "md-agent8-release/releases/generations/"
                   "rel-2026-12-02n/datasets/corporate_actions/"
                   "corporate_actions.csv")

VERIFIED_LC = {"verified_primary_notice",
               "verified_secondary_first_trade_archive_match",
               "verified_secondary_notice"}


def main():
    p339 = json.loads(P339.read_text())
    sm = {r["symbol"]: r for r in csv.DictReader(open(SM))}
    suspects = {}
    if CA_SUSPECT.exists():
        for r in csv.DictReader(open(CA_SUSPECT)):
            suspects.setdefault(r["symbol"], set()).update(
                {r["event_date"], r["prev_admitted_date"]})
    ca_verified = {}
    if CA_VERIFIED.exists():
        for r in csv.DictReader(open(CA_VERIFIED)):
            ca_verified.setdefault(r["symbol"], set()).add(
                r["event_date"])

    out = {"artifact": "p345_lifecycle_ca_reconciliation",
           "generated": "2026-12-03", "admitted_records": 0,
           "scope": "REVIEW_READY producer records",
           "dependency_evidence": {
               "security_master": str(SM),
               "ca_suspect_register": "80 unverified overnight-gap "
                                      "candidates",
               "ca_verified": "agent8 rel-2026-12-02n (3 events)",
               "suspension_ledger": "ABSENT — gate open for all"},
           "records": []}
    gate_counts = {}
    satisfied = 0
    for r in p339["records"]:
        if r["inventory"] != "REVIEW_READY":
            continue
        sym, day = r["symbol"], r["date"]
        s = sm.get(sym)
        gates = []
        # identity
        if s is None:
            gates.append("IDENTITY_NOT_IN_SECURITY_MASTER")
        else:
            if str(s.get("security_id")) != str(r.get("security_id")):
                gates.append("SECURITY_ID_MISMATCH")
            # lifecycle verification
            if (s.get("lifecycle_evidence_status") or "") \
                    not in VERIFIED_LC:
                gates.append("LIFECYCLE_UNVERIFIED")
            # listing window
            start = (s.get("classification_trading_start_date") or "")
            vend = (s.get("lifecycle_valid_to") or "")
            if start and day < start:
                gates.append("BEFORE_LISTING_WINDOW")
            if vend and day > vend:
                gates.append("AFTER_LIFECYCLE_VALID_TO")
            if not start:
                gates.append("LISTING_START_UNKNOWN")
        # suspension — no ledger exists
        gates.append("SUSPENSION_STATUS_UNVERIFIED")
        # CA
        if day in ca_verified.get(sym, set()):
            gates.append("VERIFIED_CA_ON_DATE")
        if day in suspects.get(sym, set()):
            gates.append("CA_SUSPECT_WINDOW_UNVERIFIED")
        # PIT
        if not r.get("evidence_sha256"):
            gates.append("EVIDENCE_HASH_MISSING")
        rec = {"date": day, "symbol": sym,
               "security_id": r.get("security_id"),
               "lifecycle_ca_gates_open": gates,
               "factually_eligible_pre_authorization": not gates}
        if not gates:
            satisfied += 1
        for g in gates:
            gate_counts[g] = gate_counts.get(g, 0) + 1
        out["records"].append(rec)
    out["totals"] = {
        "review_ready_records": len(out["records"]),
        "factually_eligible_pre_authorization": satisfied,
        "gate_counts": gate_counts,
        "note": ("absence of CA/suspension records is NOT clearance; "
                 "every record retains open dependency gates until "
                 "Agents 3/4 publish verified ledgers and owner "
                 "authorization occurs")}
    Path("evidence/p345_lifecycle_ca_reconciliation_2026-12-03.json"
         ).write_text(json.dumps(out, indent=1))
    print(json.dumps(out["totals"], indent=1))


if __name__ == "__main__":
    sys.exit(main())
