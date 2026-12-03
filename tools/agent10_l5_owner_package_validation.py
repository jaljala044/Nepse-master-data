#!/usr/bin/env python3
"""C04 — owner review package integrity validation.

Validates evidence/agent10_l5_owner_review_package_2026-12-03.csv:
  * exactly 1,397 records, unique record_id AND unique
    (security_id, trade_date, affected_field) keys
  * every decision == DEFER (default), decision_note may be empty
  * original_value/proposed_value present; price_basis in allowed set
  * original_source_hash + replacement_source_hash are 64-hex
  * calendar/chronology/lifecycle statuses populated; CA restrictions
    field present (explicit, may be 'none_known')
  * NO signature/attestation columns or values (unsigned package)
  * emits the complete package SHA-256

Evidence: evidence/agent10_l5_owner_package_validation_2026-12-03.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
PKG = EVID / f"agent10_l5_owner_review_package_{STAMP}.csv"
OUT = EVID / f"agent10_l5_owner_package_validation_{STAMP}.json"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_BASIS = {"unadjusted", "adjusted", "raw", ""}
FORBIDDEN = ("signature", "attestation", "signer_key_id", "approved_by")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    rows = list(csv.DictReader(PKG.open()))
    problems = []

    ids = [r["record_id"] for r in rows]
    keys = [(r["security_id"], r["trade_date"], r["affected_field"])
            for r in rows]
    if len(ids) != len(set(ids)):
        problems.append("duplicate_record_id")
    if len(keys) != len(set(keys)):
        problems.append("duplicate_correction_key")
    if len(rows) != 1397:
        problems.append(f"row_count={len(rows)}")

    dec = Counter(r["decision"] for r in rows)
    if dec != {"DEFER": len(rows)}:
        problems.append(f"non_defer_decisions:{dict(dec)}")

    bad_hash = sum(
        1 for r in rows
        if not (HEX64.match(r["original_source_hash"] or "") and
                HEX64.match(r["replacement_source_hash"] or "")))
    if bad_hash:
        problems.append(f"bad_source_hashes:{bad_hash}")

    bad_basis = [r["record_id"] for r in rows
                 if r["price_basis"] not in ALLOWED_BASIS]
    if bad_basis:
        problems.append(f"bad_price_basis:{len(bad_basis)}")

    missing_ev = sum(
        1 for r in rows
        if not (r["original_value"] and r["proposed_value"]))
    if missing_ev:
        problems.append(f"missing_values:{missing_ev}")

    missing_status = sum(
        1 for r in rows
        if not (r["calendar_status"] and r["chronology_status"]
                and r["lifecycle_eligibility"]))
    if missing_status:
        problems.append(f"missing_status_fields:{missing_status}")

    # explicit restrictions: field must exist (value may be none_known)
    no_ca_field = sum(1 for r in rows
                      if "corporate_action_restrictions" not in r)
    if no_ca_field:
        problems.append("missing_ca_field")

    header = list(rows[0].keys()) if rows else []
    sig_cols = [c for c in header if any(f in c.lower()
                                         for f in FORBIDDEN)]
    sig_vals = sum(
        1 for r in rows
        if any("hmac-sha256" in str(v) or "p166.v1" in str(v)
               for v in r.values()))
    if sig_cols or sig_vals:
        problems.append(f"signature_artifacts:cols={sig_cols},"
                        f"vals={sig_vals}")

    report = {
        "artifact": f"agent10_l5_owner_package_validation_{STAMP}",
        "package": PKG.name,
        "package_sha256": sha256_file(PKG),
        "rows": len(rows),
        "unique_record_ids": len(set(ids)),
        "unique_correction_keys": len(set(keys)),
        "decision_counts": dict(dec),
        "bad_source_hashes": bad_hash,
        "missing_values": missing_ev,
        "missing_status_fields": missing_status,
        "signature_columns": sig_cols,
        "signature_values": sig_vals,
        "problems": problems,
        "valid": not problems,
        "cohort_note": ("1,397 Agent-10 staged correction records — "
                        "separate from Agent 8's 146 REVIEW_READY "
                        "decisions + 3 unresolved cases"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps(report, indent=1, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())
