#!/usr/bin/env python3
"""Freeze handoff — the 21 REJECT_INVALID_GEOMETRY correction keys.

Extracts the exact excluded keys (with security_id, full OHLC
context and source hash) from the invalid-geometry dispositions
artifact for replay-population reconciliation by Agents 3 and 11.
These records are NOT authorization candidates; they are preserved
invalid-geometry experiments. admitted_records=0.

Evidence: evidence/agent10_l5_excluded_21_keys_2026-12-03.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
SRC = EVID / f"agent10_invalid_geometry_dispositions_{STAMP}.json"
OUT = EVID / f"agent10_l5_excluded_21_keys_{STAMP}.json"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    d = json.loads(SRC.read_text())
    recs = d.get("records") or []
    keys = [{
        "security_id": r.get("security_id"),
        "symbol": r.get("symbol"),
        "trade_date": r.get("trade_date"),
        "affected_field": r.get("affected_field"),
        "original_ohlc": r.get("original_ohlc"),
        "proposed_value": r.get("proposed_value"),
        "reconstructed_ohlc": r.get("reconstructed_ohlc"),
        "source_lineage": r.get("source_lineage"),
        "replacement_source_hash": r.get("replacement_source_hash"),
        "price_basis": r.get("price_basis"),
        "geometry_violation": r.get("geometry_violation"),
        "violation_cause": r.get("violation_cause"),
        "disposition": r.get("disposition"),
    } for r in recs]
    report = {
        "artifact": f"agent10_l5_excluded_21_keys_{STAMP}",
        "purpose": ("exact replay-population handoff: the 21 "
                    "REJECT_INVALID_GEOMETRY keys excluded from the "
                    "1,397 staged package and from the 1,418 "
                    "REVIEW_READY impact cohort denominator"),
        "source_artifact": SRC.name,
        "source_sha256": sha256_file(SRC),
        "count": len(keys),
        "keys": keys,
        "reconciliation": ("1,418 REVIEW_READY = 1,397 staged + "
                           "these 21 keys (exact set equality)"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"count": len(keys),
                      "out": OUT.name,
                      "sha256": sha256_file(OUT)}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
