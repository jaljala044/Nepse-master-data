#!/usr/bin/env python3
"""C05 — cross-agent correction handoff manifest.

Assembles the compatible research artifacts delivered to each
consuming agent, with sha256 digests, compatibility notes and honest
NOT_COMPUTABLE markers. Unsigned, research-only, admitted_records=0.

Evidence: evidence/agent10_l5_c05_handoffs_2026-12-03.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
DOCS = ROOT / "docs"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_l5_c05_handoffs_{STAMP}.json"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def art(path: Path, purpose: str, note: str = "") -> dict:
    return {"path": str(path.relative_to(ROOT)),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "purpose": purpose, "note": note}


def main():
    L = "evidence/agent10_correction_request_ledger_v5_2026-12-03.csv"
    PKG = f"evidence/agent10_l5_owner_review_package_{STAMP}.csv"
    IMP = f"evidence/agent10_l5_impact_staged_{STAMP}.json"
    IMP_CSV = f"evidence/agent10_l5_impact_staged_{STAMP}.csv"
    TURN = "evidence/agent10_l5_turnover_reconciliation_2026-12-03.json"
    SIDECAR = "evidence/canonical_record_turnover_v_agent8_6ce240a7.csv"
    AUDIT = f"evidence/agent10_l5_c02_consumer_regression_{STAMP}.json"
    C03 = f"docs/AGENT10_C03_AUTHORIZATION_CONFLICTS_{STAMP}.md"

    def P(rel): return ROOT / rel

    handoffs = {
        "agent1": {
            "role": "factual certification / original-evidence recovery",
            "artifacts": [
                art(P(L), "correction ledger v5 — per-record original "
                           "and replacement provenance, 1,489 requests"),
                art(P("evidence/agent10_correction_request_ledger_v5_"
                       f"{STAMP}.json"),
                    "ledger v5 summary + provenance classifications"),
                art(P(f"evidence/agent10_integrity_audit_v5_{STAMP}."
                       "json"),
                    "v5 integrity audit: 1,489 verified replacement "
                    "bindings, 0 mismatches"),
                art(P(f"evidence/agent10_v5_synthetic_integration_"
                       f"{STAMP}.json"),
                    "synthetic v5 end-to-end integration evidence"),
                art(P(f"evidence/agent10_l5_impact_reconciliation_"
                       f"{STAMP}.json"),
                    "exact key reconciliation 1418=1397+21"),
            ],
            "asks": ["recover original volume/turnover bytes for the "
                     "60+6 INCOMPLETE records if authorized archives "
                     "surface; no repeat searches of exhausted sources"],
            "compatibility": "CSV schema stable since v2; v5 adds "
                             "provenance_class + basis fields",
        },
        "agent3": {
            "role": "historical impact replay / certified-history "
                    "consumer",
            "artifacts": [
                art(P(IMP), "staged-only before/after impact per candle "
                            "(1,397 records)"),
                art(P(IMP_CSV), "flat per-candle impact rows"),
                art(P(PKG), "unsigned owner review package (DEFER "
                            "default) — NOT an approval"),
            ],
            "asks": ["replay impact against certified-history consumer "
                     "@34a8eab8 (consumer file unchanged since "
                     "c2695417); note revocation-file gap flagged in "
                     "C03 doc"],
            "compatibility": "consumer verified ADMITTED_FOR_RESEARCH "
                             "on synthetic bundle; PIT cutoff enforced",
        },
        "agent5": {
            "role": "broker turnover reconciliation",
            "artifacts": [
                art(P(TURN), "turnover reconciliation: 0 staged turnover "
                             "corrections, 54 volume corrections, "
                             "EXACT_AGREE corroborations"),
                art(P(SIDECAR), "Agent 8 certified turnover sidecar "
                                "(83,534 rows) — consumable via "
                                "verified_turnover.py"),
            ],
            "asks": ["broker footprint dependencies remain "
                     "NOT_COMPUTABLE from OHLCV corrections; reconcile "
                     "broker aggregates against sidecar, not ledger"],
            "compatibility": "sidecar sha256 pinned; verified_turnover "
                             "rejects wrong expected-sha256",
        },
        "agent6": {
            "role": "indicator impact",
            "artifacts": [
                art(P(IMP), "indicator deltas: MA-20, ret5/ret20 at "
                            "horizons 0/1/5/20/60; 53 candles with "
                            "nonzero deltas"),
                art(P(IMP_CSV), "per-candle flat rows"),
            ],
            "asks": ["consume indicator_deltas for scoring-impact "
                     "simulation; Wyckoff/VSA marked NOT_AFFECTED/"
                     "AFFECTED per candle; frozen weights unchanged"],
            "compatibility": "research simulation only — NOT canonical "
                             "replacement values",
        },
        "agent7": {
            "role": "chronology validation",
            "artifacts": [
                art(P(PKG), "per-record calendar_status / "
                            "chronology_status / lifecycle_eligibility"),
                art(P(L), "ledger v5 with effective-dated identity"),
            ],
            "asks": ["validate chronology_status=SESSION for all 1,397 "
                     "staged records against canonical calendar; "
                     "pre-2015 records excluded by construction"],
            "compatibility": "all staged records >=2015 and "
                             "lifecycle_eligible",
        },
        "agent8": {
            "role": "canonical release",
            "artifacts": [
                art(P(L), "ledger v5 corrections for release-gate "
                          "request"),
                art(P(f"evidence/agent10_l5_production_consumers_"
                       f"{STAMP}.json"),
                    "full pipeline run @6ce240a7 (files byte-identical "
                    "to ed9ef0c5)"),
                art(P(f"evidence/agent10_l5_c02_production_consumers_"
                       f"{STAMP}.json"),
                    "pipeline re-run @ed9ef0c5"),
                art(P(f"docs/AGENT10_A95_TRANSFER_{STAMP}.md"),
                    "A95 transfer request"),
                art(P(C03), "authorization-conflict policy review + "
                            "semantic-change proposals"),
            ],
            "asks": ["owner_decision_package.py covers the 146 "
                     "REVIEW_READY cohort — keep separate from the "
                     "1,397 staged package; consider documenting "
                     "REJECT-does-not-revoke semantics (C03)"],
            "compatibility": "release_gate p166.v1 verified; synthetic "
                             "keyring only",
        },
        "agent9": {
            "role": "scanner and PWA integration",
            "artifacts": [
                art(P(IMP), "downstream impact markers: scanner signals "
                            "and backtests honestly NOT_COMPUTABLE_"
                            "FROM_OHLCV where unsupported"),
                art(P(PKG), "unsigned review package for decision "
                            "surfacing in PWA"),
            ],
            "asks": ["surface DEFER-default decisions in review UI; "
                     "do not treat staged records as admitted; "
                     "market_turnover_features adapter @34a8eab8 is "
                     "standalone/synthetic — not wired to live feeds"],
            "compatibility": "no production promotion path; "
                             "production_promotion_allowed=false",
        },
    }

    missing = [a["path"] for h in handoffs.values()
               for a in h["artifacts"]
               if not (ROOT / a["path"]).exists()]
    report = {
        "artifact": f"agent10_l5_c05_handoffs_{STAMP}",
        "generated_by": "agent10 on agent10/l5-production-consumer-"
                        "qualification",
        "handoffs": handoffs,
        "missing_artifacts": missing,
        "all_artifacts_present": not missing,
        "admitted_records": 0,
        "research_only": True,
        "no_real_signatures": True,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"all_present": not missing,
                      "missing": missing}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
