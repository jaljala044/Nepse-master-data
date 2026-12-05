#!/usr/bin/env python3
"""Agent-4: independent acceptance package for Agent 11.

Bundles every Agent-4 evidence artifact with sha256, generation
metadata, strict status labels, test commands and known blockers so
Agent 11 can audit without re-deriving the inventory.

Emits evidence/p_agent4_agent11_acceptance_package_2026-12-03.json
admitted_records=0.
"""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
OUT = EV / "p_agent4_agent11_acceptance_package_2026-12-03.json"

ARTIFACTS = [
    "p_agent4_ocr_738_index_2026-12-03.json",
    "p_agent4_ocr_ca_notices_index_2026-12-03.json",
    "p_agent4_ca_notice_ocr_register_2026-12-03.json",
    "p_agent4_ca_evidence_ledger_2026-12-03.json",
    "p_agent4_ca_verification_pass_2026-12-03.json",
    "p_agent4_ca_candidate_reconciliation_2026-12-03.json",
    "p_agent4_suspension_resumption_ledger_2026-12-03.json",
    "p_agent4_p350_conflict_overlap_2026-12-03.json",
    "p_agent4_p355_resolution_evidence_2026-12-03.json",
    "p_agent4_app_ca_conflict_join_2026-12-03.json",
    "p_agent4_app_ca_event_timeline_2026-12-03.json",
    "p_agent4_app_ca_docs_index_2026-12-03.json",
    "p_agent4_app_ca_ocr_register_2026-12-03.json",
    "p_agent4_merger_structured_evidence_2026-12-03.json",
    "p_agent4_merger_review_package_v3_2026-12-03.json",
    "p_agent4_bs_ad_audit_2026-12-03.json",
    "p_agent4_ocr_progress_register_2026-12-03.json",
    "p_agent4_no_text_layer_review_register_2026-12-02.json",
    "p_agent4_nepse_app_ca_records_2026-12-02.jsonl",
    "p158_acquisition_ledger.json",
]

TOOLS = [
    "tools/p_agent4_ocr_batch_generic.py",
    "tools/p_agent4_ca_verification.py",
    "tools/p_agent4_bs_ad_audit.py",
    "tools/p_agent4_p355_resolution_evidence.py",
    "tools/p_agent4_app_ca_conflict_join.py",
    "tools/p_agent4_app_ca_event_timeline.py",
    "tools/p_agent4_app_ca_doc_acquire.py",
    "tools/p_agent4_app_ca_ocr_register.py",
    "tools/p_agent4_ocr_progress_register.py",
]


def sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def main():
    arts = []
    for name in ARTIFACTS:
        p = EV / name
        if p.exists():
            try:
                d = json.loads(p.read_text())
                meta = {k: d.get(k) for k in
                        ("artifact", "generated", "agent", "admitted_records")
                        if k in d}
            except Exception:
                meta = {"artifact": name}
        else:
            meta = {"artifact": name, "status": "MISSING"}
        arts.append({"file": f"evidence/{name}",
                     "sha256": sha(p), "bytes": p.stat().st_size
                     if p.exists() else None, **meta})
    tools = [{"file": t, "sha256": sha(ROOT / t)} for t in TOOLS]

    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    branch = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True, text=True).stdout.strip()

    out = {
        "artifact": "p_agent4_agent11_acceptance_package",
        "generated": datetime.now(timezone.utc).isoformat(),
        "agent": 4,
        "branch": branch, "head": head,
        "task": "T15 final acceptance package for Agent 11",
        "artifacts": arts,
        "tools": tools,
        "verification_commands": [
            "python3 -m unittest test_p_agent4_ocr_integrity -v",
            "python3 -m unittest discover",
            "python3 tools/p_agent4_ca_verification.py",
            "python3 tools/p_agent4_bs_ad_audit.py",
            "python3 tools/p_agent4_app_ca_event_timeline.py",
        ],
        "statuses": {
            "ocr_738_batch": "IN_PROGRESS (~500/720 unique payloads; "
                             "resumable, sha-bound checkpoints)",
            "ocr_ca_notices": "VERIFIED_COMPLETE (252/252)",
            "app_ca_pdf_fetch": "IN_PROGRESS (~377/724 filePaths; "
                                "resumable ledger)",
            "app_ca_ocr": "NOT_STARTED (register builder ready; "
                          "queued behind financial batch)",
            "ca_evidence_ledger": "READY_FOR_INDEPENDENT_REVIEW "
                                  "(443 entries, all UNVERIFIED tiers)",
            "p355_conflict_resolution": "READY_FOR_INDEPENDENT_REVIEW "
                                        "(667 records joined to app "
                                        "filings; 156 OCR-candidate "
                                        "events)",
            "suspension_ledger": "READY_FOR_INDEPENDENT_REVIEW "
                                 "(qualified events only; intervals "
                                 "UNKNOWN where unevidenced)",
            "merger_review": "READY_FOR_INDEPENDENT_REVIEW "
                             "(38 docs, UNVERIFIED_OCR_REVIEW)",
        },
        "blockers": [
            "merger ratios/effective dates: human review required",
            "MEGA/RSDC/SIFC/SMH/PICL/BHPL: BLOCKED_EXTERNAL",
            "hosted CI: no gh/token locally; verified via push",
            "app-CA ratio units unverified pending notice PDFs",
        ],
        "admitted_records": 0,
        "financial_declaration": {
            "additional_development_expenditure": "$0",
            "additional_monthly_operating_expenditure": "$0",
            "paid_services_activated": "NONE",
            "production_ai_recommendations": "DISABLED",
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("wrote", OUT.name, "head", head[:8])


if __name__ == "__main__":
    main()
