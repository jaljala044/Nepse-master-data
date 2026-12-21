#!/usr/bin/env python3
"""Agent-4 T09 — refresh independent review package (C20).

Replaces the 794-record round-2 package with current 2,168-record
evidence, binds exact sha256 of every artifact, and lists explicit
approval/rejection evidence for ChatGPT Work. No self-approval.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
OUT = EV / "p_agent4_independent_review_package_v2_2026-12-02.json"

FILES = [
    "p_agent4_ca_events_normalized_2026-12-02.jsonl",
    "p_agent4_ca_reconciliation_2026-12-02.json",
    "p_agent4_ca_consolidated_events_2026-12-02.json",
    "p_agent4_ca_conflict_adjudication_2026-12-02.json",
    "p_agent4_june26_ca_clearance_2026-12-02.json",
    "p_agent4_field_correction_clearance_2026-12-02.json",
    "p_agent4_consumer_integration_2026-12-02.json",
    "p_agent4_predecessor_ca_dispositions_2026-12-02.json",
    "p_agent4_predecessor_merger_timelines_2026-12-02.json",
    "p_agent4_predecessor_merger_news_2026-12-02.json",
    "p_agent4_p170_remaining209_2026-12-02.json",
    "p_agent4_t07_nmb_discrepancy_decision_2026-12-02.json",
    "p_agent4_price_basis_reassessment_2026-12-02.json",
    "p_agent4_ca_pdf_extraction_summary.json",
    "p_agent4_blockers_2026-12-02.json",
    "p_agent4_adjustment_consumer_test_2026-12-02.json",
]
TOOLS = [
    "p_agent4_adjustment_engine.py",
    "p_agent4_backward_adjustment.py",
    "p_agent4_authenticated_adjustment.py",
    "p_agent4_ca_normalize_reconcile.py",
    "p_agent4_ca_conflict_adjudication.py",
    "p_agent4_june26_ca_clearance.py",
    "p_agent4_field_correction_clearance.py",
    "p_agent4_consumer_integration.py",
    "p_agent4_nepse_app_ca_acquire.py",
    "p_agent4_nepse_app_ca_normalize.py",
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    hashes = {}
    missing = []
    for f in FILES:
        p = EV / f
        if p.exists():
            hashes[f] = sha(p)
        else:
            missing.append(f)
    tool_hashes = {}
    for t in TOOLS:
        p = ROOT / "tools" / t
        if p.exists():
            tool_hashes[t] = sha(p)
        else:
            missing.append("tools/" + t)

    recon = json.loads((EV / "p_agent4_ca_reconciliation_2026-12-02.json")
                       .read_text())
    adj = json.loads((EV / "p_agent4_ca_conflict_adjudication_2026-12-02.json")
                     .read_text())
    n_records = sum(1 for _ in open(
        EV / "p_agent4_ca_events_normalized_2026-12-02.jsonl"))

    doc = {
        "artifact": "p_agent4_independent_review_package_v2",
        "generated": "2026-12-02", "agent": 4, "task": "T09/C20",
        "supersedes": "p_agent4_independent_review_package_2026-12-02.json "
                      "(794-record stats)",
        "for": "ChatGPT Work independent review — no self-approval",
        "current_inventory": {
            "normalized_records": n_records,
            "multi_record_groups": recon["counts"]["multi_record_groups"],
            "revised_or_conflicting":
                recon["counts"]["revised_or_conflicting"],
            "adjudication": adj["classification_counts"],
            "acquisition_files": "980 endpoint payloads "
                "(562 security_master+P155 cohort + 418 P170 remaining-209)",
            "fetch_failures": 0,
        },
        "approval_evidence": {
            "agm_final_approvals":
                "30/36 conflicts FINAL_APPROVED_AT_AGM via agmNotice "
                "amounts; see conflict_adjudication artifact",
            "june26_ca_clearance":
                "150/189 priority-tail CA_CLEAR_RAW_COMPARABILITY",
            "field_clearance":
                "6517/8141 fields RAW_COMPARABLE_NO_CA_IN_WINDOW",
            "predecessor_merger_milestones":
                "11/21 symbols with dated company-news merger milestones",
        },
        "rejection_evidence": {
            "unverified_exdate_events":
                "1624 fields CA_EVENT_WINDOW_UNVERIFIED remain HOLD",
            "no_coverage": "6 june26 symbols + any symbol outside "
                           "490-equity register",
            "predecessor_ratios": "0 verified merger ratios — scanned "
                                  "Devanagari PDFs + no OCR engine",
            "declared_unattested":
                "all 2168 NEPSE-app records DECLARED_UNATTESTED; "
                "C16-C19 gates reject them for adjustment",
        },
        "outstanding_restrictions": [
            "978 no_text_layer P158 PDFs + 29 scanned merger docs",
            "29->36 revised/conflicting proposals; 5 NO_AGM_EVIDENCE + "
            "1 AGM_AMOUNTS_DIFFER + BHPL cancellation",
            "222 FY-overlap price-basis restrictions (symbols outside "
            "acquisition cohort)",
            "NMB scope-exclusion remains INFERRED",
        ],
        "artifact_sha256": hashes,
        "tool_sha256": tool_hashes,
        "missing_files": missing,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(doc, indent=1))
    print(json.dumps({"records": n_records, "missing": missing,
                      "out": str(OUT)}, indent=1))


if __name__ == "__main__":
    main()
