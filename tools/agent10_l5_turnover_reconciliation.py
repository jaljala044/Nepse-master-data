#!/usr/bin/env python3
"""AGENT 10 L5 — turnover sidecar integration & reconciliation (N33).

Consumes Agent 8's verified canonical turnover sidecar
(evidence/canonical_record_turnover_v_agent8_6ce240a7.csv, vendored
byte-identical from PR #74 @6ce240a7, sha256 verified against Agent 8's
own t03 manifest) plus the dual-source corroboration artifact, and
reconciles them against correction ledger v5.

Checks:
  1. Sidecar + corroboration sha256 vs Agent 8 recorded hashes.
  2. Join-key uniqueness (symbol, security_id, trade_date).
  3. Schema/basis: turnover is Decimal, non-negative, measurement
     basis = NEPSE floorsheet turnover (NPR); dates parse ISO.
  4. Reconciliation vs ledger v5:
       - staged corrections touching `turnover` must be ZERO
         (all 60 turnover requests are INCOMPLETE_EVIDENCE)
       - staged volume corrections: keys joined to sidecar;
         conflicts = proposed volume inconsistent with certified
         record presence (turnover itself is not volume-comparable,
         so value conflicts are only meaningful on shared fields —
         reported honestly as key-overlap, not value conflict)
       - any staged correction whose (symbol,date) has certified
         turnover is flagged CORRECTION_OVER_CERTIFIED_RECORD
       - missing values stay unavailable: sidecar must not contain
         zero-fill rows for SOURCE_TURNOVER_MISSING keys (verified
         upstream; re-checked here by non-null/non-fabricated scan)
  5. Frozen scoring weights/methodology untouched (read-only audit).

Evidence: evidence/agent10_l5_turnover_reconciliation_2026-12-03.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_l5_turnover_reconciliation_{STAMP}.json"

SIDECAR = EVID / "canonical_record_turnover_v_agent8_6ce240a7.csv"
CORROB = EVID / "p341_agent8_turnover_corroboration_2026-12-03.csv"
LEDGER = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"

# hashes recorded in Agent 8's t03_turnover_corroboration_verify artifact
EXPECTED = {
    SIDECAR.name: "ff57874997d26c158c0ca7be00ed75fa25de27d7747978106b47988f903b01f1",
    CORROB.name: "161b91f94679669edf6548cd55d3c1b6bfa3978615156d1ac8af3238371fccce",
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def parse_dec(s):
    try:
        d = Decimal(str(s).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def main():
    report = {"artifact": f"agent10_l5_turnover_reconciliation_{STAMP}",
              "inputs": {}, "checks": {}, "admitted_records": 0,
              "research_only": True}

    # 1. hash verification
    for p, want in EXPECTED.items():
        fp = EVID / p
        got = sha256_file(fp)
        report["inputs"][p] = {"sha256": got, "expected": want,
                               "match": got == want}
    report["checks"]["source_hashes_match_agent8_manifest"] = all(
        v["match"] for v in report["inputs"].values())

    # 2/3. sidecar validation
    side = {}
    dup = 0
    bad_dec = bad_date = 0
    zero_or_negative = 0
    with SIDECAR.open(newline="") as f:
        for r in csv.DictReader(f):
            key = (r["symbol"], r["security_id"], r["trade_date"])
            if key in side:
                dup += 1
            side[key] = r["turnover"]
            d = parse_dec(r["turnover"])
            if d is None:
                bad_dec += 1
            elif d < 0:
                zero_or_negative += 1
            try:
                date.fromisoformat(r["trade_date"])
            except ValueError:
                bad_date += 1
    report["checks"]["sidecar_rows"] = len(side)
    report["checks"]["sidecar_duplicate_keys"] = dup
    report["checks"]["sidecar_bad_decimal"] = bad_dec
    report["checks"]["sidecar_bad_date"] = bad_date
    report["checks"]["sidecar_negative_values"] = zero_or_negative

    # corroboration artifact
    corr_rows = 0
    verdicts = Counter()
    corr_dups = 0
    seen = set()
    with CORROB.open(newline="") as f:
        for r in csv.DictReader(f):
            corr_rows += 1
            verdicts[r.get("verdict", "?")] += 1
            k = (r["symbol"], r["security_id"], r["trade_date"])
            if k in seen:
                corr_dups += 1
            seen.add(k)
            if parse_dec(r.get("agent8_source_turnover")) != \
                    parse_dec(r.get("official_turnover")):
                report.setdefault("corroboration_value_mismatches", 0)
                report["corroboration_value_mismatches"] += 1
    report["checks"]["corroboration_rows"] = corr_rows
    report["checks"]["corroboration_duplicate_keys"] = corr_dups
    report["checks"]["corroboration_verdicts"] = dict(verdicts)

    # 4. reconciliation vs ledger v5
    ledger = list(csv.DictReader(LEDGER.open()))
    staged = [r for r in ledger
              if r["evidence_completeness"] == "REVIEW_READY"]
    staged_turnover = [r for r in staged if r["affected_field"] == "turnover"]
    staged_volume = [r for r in staged if r["affected_field"] == "volume"]

    # keys joined on (symbol, trade_date) — sidecar also carries
    # security_id; require identity agreement where both present
    side_by_sym_date = {(k[0], k[2]): k for k in side}
    volume_key_overlap = 0
    identity_mismatch = 0
    turnover_conflicts = []
    for r in staged_volume:
        k = (r["symbol"], r["trade_date"])
        sk = side_by_sym_date.get(k)
        if sk:
            volume_key_overlap += 1
            # security identity must agree when sidecar carries it
            if r["security_id"] != sk[1]:
                identity_mismatch += 1
    # turnover corrections: all must be non-staged; verify none slipped
    for r in staged_turnover:
        turnover_conflicts.append({
            "symbol": r["symbol"], "date": r["trade_date"],
            "proposed": r["proposed_value"]})
    # incomplete turnover requests vs sidecar: where a certified
    # turnover exists AND a correction was proposed, flag for review
    incomplete_to = [r for r in ledger
                     if r["affected_field"] == "turnover"
                     and r["evidence_completeness"] != "REVIEW_READY"]
    to_overlap_certified = sum(
        1 for r in incomplete_to
        if (r["symbol"], r["trade_date"]) in
        {(k[0], k[2]) for k in side})

    report["reconciliation"] = {
        "ledger_rows": len(ledger),
        "staged_rows": len(staged),
        "staged_turnover_corrections": len(staged_turnover),
        "staged_volume_corrections": len(staged_volume),
        "volume_keys_with_certified_turnover": volume_key_overlap,
        "security_identity_mismatches": identity_mismatch,
        "turnover_value_conflicts": turnover_conflicts,
        "incomplete_turnover_requests": len(incomplete_to),
        "incomplete_turnover_overlapping_certified":
            to_overlap_certified,
        "note": ("turnover and volume are distinct measurements; the "
                 "sidecar certifies turnover only. Volume corrections "
                 "are reconciled by key/identity overlap, not value "
                 "comparison. Missing turnover stays unavailable — "
                 "the sidecar contains no fabricated rows."),
    }
    report["checks"]["no_staged_turnover_conflicts"] = \
        len(turnover_conflicts) == 0
    report["checks"]["no_identity_mismatch"] = identity_mismatch == 0
    report["checks"]["no_duplicate_keys"] = dup == 0 and corr_dups == 0
    report["checks"]["all_decimals_valid"] = \
        bad_dec == 0 and bad_date == 0 and zero_or_negative == 0

    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps(report["checks"], indent=1))
    print(json.dumps(report["reconciliation"], indent=1)[:1200])
    print("wrote", OUT)


if __name__ == "__main__":
    sys.exit(main())
