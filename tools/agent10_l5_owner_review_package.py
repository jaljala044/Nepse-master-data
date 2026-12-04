#!/usr/bin/env python3
"""AGENT 10 L5 — unsigned owner-review package (N38).

Emits a review package for the 1,397 STAGED_PENDING_APPROVAL
corrections in ledger v5. UNSIGNED: every record defaults to DEFER;
no approval is created, requested or implied. This package is distinct
from Agent 8's human-review cohort (record_approvals / P166 identity
requests) — it covers Agent 10's correction ledger only.

Outputs:
  evidence/agent10_l5_owner_review_package_2026-12-03.csv
  evidence/agent10_l5_owner_review_package_2026-12-03.json (manifest)

Columns per record: identity, trading date, affected field, original
and proposed values, price basis, source hashes, value binding,
calendar/chronology/lifecycle status, corporate-action restrictions,
rationale, confidence, population, downstream-impact reference, and a
blank-for-owner `decision` column pre-filled DEFER.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_downstream_consumer_v3 as C  # noqa: E402

EVID = ROOT / "evidence"
STAMP = "2026-12-03"
LEDGER = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"
IMPACT_CSV = EVID / f"agent10_l5_correction_impact_{STAMP}.csv"
OUT_CSV = EVID / f"agent10_l5_owner_review_package_{STAMP}.csv"
OUT_JSON = EVID / f"agent10_l5_owner_review_package_{STAMP}.json"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    ledger = list(csv.DictReader(LEDGER.open()))
    # authoritative per-key dispositions from the real consumer
    candles = C.original_candles()
    disp, stats, _ = C.evaluate(ledger, candles)
    staged_keys = {k for k, d in disp.items()
                   if d == "STAGED_PENDING_APPROVAL"}

    impact = {}
    if IMPACT_CSV.exists():
        for r in csv.DictReader(IMPACT_CSV.open()):
            impact[(r["symbol"], r["trade_date"])] = r

    records = [r for r in ledger
               if (r["symbol"], r["trade_date"], r["affected_field"])
               in staged_keys]

    fields = [
        "record_id", "security_id", "symbol", "trade_date",
        "affected_field", "original_value", "proposed_value",
        "price_basis", "original_source_hash", "replacement_source_hash",
        "source_row_ref", "source_lineage", "original_source_kind",
        "value_binding", "replacement_verified",
        "calendar_status", "chronology_status", "lifecycle_eligibility",
        "corporate_action_restrictions", "correction_rationale",
        "confidence", "population", "sources", "conflict_group",
        "evidence_completeness", "impact_status", "impact_geometry",
        "decision", "decision_note",
    ]
    n = 0
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in sorted(records, key=lambda x: (x["symbol"],
                                                x["trade_date"],
                                                x["affected_field"])):
            n += 1
            imp = impact.get((r["symbol"], r["trade_date"]), {})
            w.writerow({
                "record_id": f"A10-CORR-{n:05d}",
                "security_id": r["security_id"],
                "symbol": r["symbol"],
                "trade_date": r["trade_date"],
                "affected_field": r["affected_field"],
                "original_value": r["original_value"],
                "proposed_value": r["proposed_value"],
                "price_basis": r["price_basis"],
                "original_source_hash": r["original_source_hash"],
                "replacement_source_hash": r["replacement_source_hash"],
                "source_row_ref": r["source_row_ref"],
                "source_lineage": r["source_lineage"],
                "original_source_kind": r["original_source_kind"],
                "value_binding": r["value_binding"],
                "replacement_verified": r["replacement_verified"],
                "calendar_status": r["calendar_status"],
                "chronology_status": r["chronology_status"],
                "lifecycle_eligibility": r["lifecycle_eligibility"],
                "corporate_action_restrictions":
                    r["corporate_action_restrictions"],
                "correction_rationale": r["correction_rationale"],
                "confidence": r["confidence"],
                "population": r["population"],
                "sources": r["sources"],
                "conflict_group": r["conflict_group"],
                "evidence_completeness": r["evidence_completeness"],
                "impact_status": imp.get("status", ""),
                "impact_geometry": (
                    f"{imp.get('geometry_before')}->"
                    f"{imp.get('geometry_after')}"
                    if imp else ""),
                "decision": "DEFER",
                "decision_note": "",
            })

    manifest = {
        "artifact": f"agent10_l5_owner_review_package_{STAMP}",
        "records": n,
        "default_decision": "DEFER",
        "decision_options": ["APPROVE", "REJECT", "DEFER"],
        "unsigned": True,
        "note": ("staged correction records only — distinct from "
                 "Agent 8's human-review cohort; no signature or "
                 "approval is created by this package"),
        "csv_sha256": sha256_file(OUT_CSV),
        "field_counts": dict(Counter(
            r["affected_field"] for r in records)),
        "symbol_count": len({r["symbol"] for r in records}),
        "consumer_dispositions": dict(stats),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT_JSON.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    sys.exit(main())
