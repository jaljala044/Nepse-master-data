"""Read-only certification ledger diagnostic; never authorizes admission.

Inputs must match independently obtained SHA-256 pins. Hash matching
establishes integrity, not signer identity or correctness of source evidence.
"""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date
from pathlib import Path

KEYS = ("symbol", "security_id", "trade_date")
GATES = ("identity", "lifecycle", "session", "source_bytes",
         "source_provenance", "price_basis", "ca_clearance",
         "point_in_time", "admission_authority", "raw_price_eligible",
         "raw_price_authenticated", "adjusted_series_eligible",
         "turnover_evidence")
FIELDS = KEYS + GATES + ("eligible",)
TURNOVER_OK = {"VERIFIED", "RAW_UNADJUSTED",
               "SOURCE_TURNOVER_PRESENT_NOT_CARRIED"}


def pinned_bytes(path, expected):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("input SHA-256 mismatch")
    return data


def diagnose(ledger, summary, ledger_sha256, summary_sha256):
    raw = pinned_bytes(ledger, ledger_sha256)
    meta = json.loads(pinned_bytes(summary, summary_sha256))
    if meta.get("kind") != "canonical_record_certification":
        raise ValueError("unexpected summary kind")
    if meta.get("methodology_version") != "release_gate.v1":
        raise ValueError("unsupported certification methodology")
    if meta.get("ledger") != Path(ledger).name:
        raise ValueError("summary ledger identity mismatch")
    if not meta.get("generation_id") or not meta.get("generation_manifest_sha256"):
        raise ValueError("missing generation binding")
    if type(meta.get("admitted_records")) is not int or meta["admitted_records"] != 0:
        raise ValueError("only zero-admission research ledgers supported")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    if reader.fieldnames != list(FIELDS):
        raise ValueError("unexpected ledger schema")
    counts, combinations, statuses = Counter(), Counter(), Counter()
    cohort_combinations, pairwise, symbols = Counter(), Counter(), Counter()
    seen = set()
    rows = raw_valid = turnover_ready = cohort = mismatches = 0
    for row in reader:
        if None in row or any(v is None or not v.strip() for v in row.values()):
            raise ValueError("malformed ledger row")
        sid, td = row["security_id"], row["trade_date"]
        if date.fromisoformat(td).isoformat() != td:
            raise ValueError("noncanonical trade date")
        key = (sid, td)
        if key in seen:
            raise ValueError("duplicate security/date key")
        seen.add(key)
        if row["eligible"] not in {"BLOCKED", "ELIGIBLE"}:
            raise ValueError("unknown eligibility status")
        blockers = []
        for gate in GATES:
            value = row[gate]
            allowed = (TURNOVER_OK if gate == "turnover_evidence"
                       else {"RAW_UNADJUSTED"} if gate == "price_basis"
                       else {"VERIFIED"})
            if value not in allowed:
                blockers.append(gate)
                counts[gate] += 1
                statuses[gate + "=" + value] += 1
        combo = "|".join(blockers) or "NONE"
        combinations[combo] += 1
        for i, left in enumerate(blockers):
            for right in blockers[i + 1:]:
                pairwise[left + "|" + right] += 1
        rows += 1
        symbols[row["symbol"]] += 1
        raw_valid += row["raw_price_eligible"] == "VERIFIED"
        turnover_ready += row["turnover_evidence"] in TURNOVER_OK
        if (row["raw_price_eligible"] == "VERIFIED" and
                row["turnover_evidence"] in TURNOVER_OK):
            cohort += 1
            cohort_combinations[combo] += 1
        mismatches += (row["eligible"] == "ELIGIBLE") != (not blockers)
        counts["ledger_" + row["eligible"]] += 1
    for field, observed in (("records", rows),
                            ("eligible_records", counts["ledger_ELIGIBLE"]),
                            ("blocked_records", counts["ledger_BLOCKED"]),
                            ("raw_price_eligible_records", raw_valid)):
        if type(meta.get(field)) is not int or meta[field] != observed:
            raise ValueError("summary count mismatch: " + field)
    approval = meta.get("gate_approval") or {}
    return {
        "generation_id": meta["generation_id"],
        "generation_manifest_sha256": meta["generation_manifest_sha256"],
        "ledger_sha256": ledger_sha256,
        "summary_sha256": summary_sha256,
        "rows": rows,
        "unique_symbols": len(symbols),
        "ledger_eligible": counts["ledger_ELIGIBLE"],
        "ledger_blocked": counts["ledger_BLOCKED"],
        "raw_price_valid_reported": raw_valid,
        "turnover_compatible_reported": turnover_ready,
        "raw_and_turnover_recovery_cohort": cohort,
        "recovery_cohort_blocker_combinations": dict(cohort_combinations),
        "blockers": {g: counts[g] for g in GATES},
        "blocker_status_counts": dict(statuses),
        "exact_blocker_combinations": dict(combinations),
        "pairwise_blocker_overlap": dict(pairwise),
        "ledger_vs_strict_dimension_mismatches": mismatches,
        "legacy_plaintext_approval_reported": approval.get("legacy_plaintext_approval"),
        "authorization_verified_by_this_tool": False,
        "source_evidence_reverified_by_this_tool": False,
        "admission_performed": False,
        "admitted_records": 0,
        "production_activation": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--ledger-sha256", required=True)
    parser.add_argument("--summary-sha256", required=True)
    args = parser.parse_args()
    try:
        report = diagnose(args.ledger, args.summary,
                          args.ledger_sha256, args.summary_sha256)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(2, "Diagnostic rejected: " + str(exc) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
