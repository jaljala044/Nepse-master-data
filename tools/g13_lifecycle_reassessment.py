#!/usr/bin/env python3
"""G13 — reassess the 8,014 factual candidates against the G12
effective-dated security master.

Eligible set = P350 7,574 + P355 440 upgraded (nonzero-dist exclusions
removed). Lifecycle dimension upgrade rule (conservative):
  VERIFIED_LISTED_OBSERVED iff instrument_class==EQUITY AND
  listing_date <= trade_date AND snapshot_active_status=='A'.
Suspension intervals remain UNVERIFIED (separate dimension, Agents 4/10).
No promotion to fully certified; owner authorization unchanged.
"""
import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XW = ROOT / "evidence/p354_certification_crosswalk_2026-12-03.csv"
P355 = ROOT / "evidence/p355_ca_window_conflict_resolution_2026-12-03.json"
MASTER = ROOT / "evidence/g12_effective_dated_security_master_2026-12-04.csv"
OUT = ROOT / "evidence/g13_lifecycle_reassessment_2026-12-04.json"


def main():
    p355 = json.loads(P355.read_text())
    upgraded = {(r["date"], r["symbol"])
                for r in p355["records"]
                if r["resolution_class"] == "ZERO_DIST_NO_CA_MENTION"}
    # identity join on (symbol, security_id) — a symbol match with a
    # different security_id is an identity conflict, not a match
    master = {(r["symbol"], r["security_id"]): r
              for r in csv.DictReader(open(MASTER))}
    master_by_sym = {}
    for r in csv.DictReader(open(MASTER)):
        master_by_sym.setdefault(r["symbol"], []).append(r)
    rows = list(csv.DictReader(open(XW)))
    eligible = [r for r in rows
                if r["final_disposition"] ==
                "FACTUALLY_ELIGIBLE_OWNER_PENDING"
                or (r["trade_date"], r["symbol"]) in upgraded]
    before = Counter(r["lifecycle_history"] for r in eligible)
    after = Counter()
    per_symbol = Counter()
    identity_conflicts = []

    # date-level TRADED evidence pre-pass: VERIFIED_LISTED_OBSERVED
    # requires a TRADED candidate row with bound evidence sha256 on the
    # record's own trading_date
    import hashlib
    stg = Path(os.environ.get(
        "NEPSE_STAGING_ROOT",
        "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
        "staging/continuous_ingest"))
    cand_by_date, cand_hashes = {}, {}
    traded_by_key = {}
    for r in eligible:
        d, s = r["trade_date"], r["symbol"]
        if d not in cand_by_date:
            cf = stg / "candidates" / f"{d}.json"
            if cf.exists():
                cand_hashes[d] = hashlib.sha256(
                    cf.read_bytes()).hexdigest()
                cand_by_date[d] = json.loads(cf.read_text())["rows"]
            else:
                cand_by_date[d] = []
        traded_by_key[(d, s)] = any(
            x.get("symbol") == s
            and x.get("trading_status") == "TRADED"
            and (x.get("evidence") or {}).get("sha256")
            for x in cand_by_date[d])
    traded_ok = sum(1 for v in traded_by_key.values() if v)
    traded_missing = len(traded_by_key) - traded_ok

    for r in eligible:
        key = (r["symbol"], r["security_id"])
        m = master.get(key)
        if m is None:
            cands = master_by_sym.get(r["symbol"], [])
            if cands:
                identity_conflicts.append(
                    {"date": r["trade_date"], "symbol": r["symbol"],
                     "record_sid": r["security_id"],
                     "master_sids": [c["security_id"] for c in cands]})
            m = None
        ok = bool(m) and m["instrument_class"] == "EQUITY" \
            and m["listing_date"] \
            and m["listing_date"] <= r["trade_date"] \
            and m["snapshot_active_status"] == "A" \
            and traded_by_key.get((r["trade_date"], r["symbol"]), False)
        new = "VERIFIED_LISTED_OBSERVED" if ok else "UNVERIFIED"
        after[new] += 1
        per_symbol[r["symbol"]] += 0 if ok else 1
    out = {
        "artifact": "g13_lifecycle_reassessment",
        "generated": "2026-12-04", "admitted_records": 0,
        "eligible_records_assessed": len(eligible),
        "derivation": "P350 7,574 + P355 440 ZERO_DIST upgrades = 8,014",
        "lifecycle_dimension": {
            "before": dict(before), "after": dict(after),
            "upgrade_rule": "EQ + official listing_date<=trade_date + "
                            "snapshot A -> VERIFIED_LISTED_OBSERVED"},
        "unchanged_gates": {
            "suspension_clearance": "UNVERIFIED (agent4 ledger "
                                    "UNVERIFIED_OCR_REVIEW; no intervals)",
            "ca_clearance": "667 restricted unchanged (agent10 "
                            "DECLARED_UNATTESTED only)",
            "point_in_time": "unchanged",
            "owner_authorization": "NOT_GRANTED",
            "production_admission": "BLOCKED"},
        "non_equity_or_unlisted_records": sum(after.values())
        - after.get("VERIFIED_LISTED_OBSERVED", 0),
        "identity_conflicts": identity_conflicts,
        "identity_conflict_count": len(identity_conflicts),
        "traded_evidence": {
            "traded_rows_verified": traded_ok,
            "traded_rows_missing": traded_missing,
            "candidate_sha256_by_date": cand_hashes,
            "semantics": "VERIFIED_LISTED_OBSERVED requires a TRADED "
                         "candidate row with bound evidence sha256 on "
                         "the record's own trading_date"},
        "symbols_still_unverified": sorted(
            s for s, n in per_symbol.items() if n > 0),
        "financial": {"budget_usd": 0},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"assessed": len(eligible),
                      "before": dict(before), "after": dict(after)}))


if __name__ == "__main__":
    sys.exit(main())
