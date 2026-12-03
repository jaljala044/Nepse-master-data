#!/usr/bin/env python3
"""P358 — turnover coverage reconciliation across denominators.

Reconciles, WITHOUT combining denominators:

  canonical population   211,311 records (Agent-8 certification)
    - SOURCE_TURNOVER_MISSING   127,777
    - PRESENT_NOT_CARRIED        83,534 -> sidecar carried 83,534
    - VERIFIED                    1,056 (pre-sidecar dim counts)
  corroborated subset     8,947 records (P341/P344 EXACT_AGREE)
  single-source remainder 74,587 records (83,534 - 8,947)
  certification cohort    11,743 records (P349/P350/P354)

Executed consumers (recorded, not re-claimed):
  - P344 consumer verification of the 8,947 (0 problems)
  - Agent-6 @3cc0fe53 turnover sidecar integration: 83,534 sidecar
    rows joined vs verified OHLCV 100%, 0 dupes/conflicts;
    474 sessions coverage-bounded; index comparison descriptive
  - Agent-9 typed import + verify-db + readbacks (P347/P353)

Zero-filling prohibited; raw vs adjusted preserved.
Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P349 = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
P354 = ROOT / "evidence/p354_certification_crosswalk_2026-12-03.csv"
CORR = ROOT / "evidence/p341_agent8_turnover_corroboration_2026-12-03.csv"
A8_CSV = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/md-agent8-release/evidence/"
    "bundle_payload_staging_bundle_rel-2026-12-02n_2026-12-02s/"
    "certification/canonical_record_certification_2026-12-02s.csv")
OUT = ROOT / "evidence/p358_turnover_coverage_reconciliation_2026-12-03.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    p349 = json.loads(P349.read_text())
    cohort = {(r["date"], r["symbol"]) for r in p349["records"]}

    corr_keys = set()
    with open(CORR) as f:
        for r in csv.DictReader(f):
            corr_keys.add((r["trade_date"], r["symbol"]))

    # Agent-8 turnover_evidence dimension over cohort keys
    te = Counter()
    cert_rows = 0
    with open(A8_CSV) as f:
        for r in csv.DictReader(f):
            if (r["trade_date"], r["symbol"]) in cohort:
                cert_rows += 1
                te[r["turnover_evidence"]] += 1

    out = {
        "artifact": "p358_turnover_coverage_reconciliation",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "denominators_kept_separate": {
            "canonical_population": 211311,
            "source_turnover_missing": 127777,
            "present_not_carried": 83534,
            "turnover_sidecar_carried": 83534,
            "corroborated_subset": len(corr_keys),
            "single_source_remainder": 83534 - len(corr_keys),
            "certification_cohort": len(cohort)},
        "cohort_turnover_evidence": {
            "cohort_keys_with_agent8_cert_row": cert_rows,
            "cohort_keys_without_agent8_cert_row":
                len(cohort) - cert_rows,
            "turnover_evidence_dimension_on_certified_subset": dict(te),
            "corroborated_records_inside_cohort":
                len(corr_keys & cohort),
            "corroborated_records_outside_cohort":
                len(corr_keys - cohort)},
        "missing_turnover_recovery": {
            "recoverable_from_new_evidence": 0,
            "reason": ("127,777 SOURCE_TURNOVER_MISSING lie outside "
                       "the 44 recovered sessions and no new "
                       "authorized source covers them; incremental "
                       "only, zero-fill prohibited")},
        "executed_consumers": [
            {"consumer": "Agent-1 P344 turnover consumer verifier",
             "commit": "agent1/p343-p347-data-closure @9c6a47b5",
             "result": "8,947/8,947 verified, 0 problems"},
            {"consumer": "Agent-6 turnover sidecar integration",
             "commit": "agent6/ohlcv-evidence-recovery @3cc0fe53",
             "result": ("83,534 sidecar rows joined 100% vs verified "
                        "OHLCV; 0 dupes/conflicts; 474 sessions "
                        "coverage-bounded; sector aggregation "
                        "BLOCKED (no effective-dated sector "
                        "membership)")},
            {"consumer": "Agent-9 typed DB import + verify-db",
             "commit": "nepse-elite-ai-scanner-pro @82af1459",
             "result": "P347 orchestrator rc=0 + P353 31/31 "
                       "rehearsal"}],
        "new_december_sessions": {
            "note": ("2026-11-30/12-01/12-02/12-03 rows all carry "
                     "official turnover (2,852 rows) — outside "
                     "canonical certification population, handed to "
                     "Agent-8 next generation (P351)")},
        "input_sha256": {"p349": sha(P349), "p354_crosswalk": sha(P354),
                         "corroboration_csv": sha(CORR),
                         "agent8_cert_csv": sha(A8_CSV)},
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out["cohort_turnover_evidence"], indent=1))


if __name__ == "__main__":
    main()
