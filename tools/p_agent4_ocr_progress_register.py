#!/usr/bin/env python3
"""Agent-4 OCR integrity round: progress register + cross-agent packages.

Reconciles the 738-doc inventory against unique payload SHA-256, reports
per-status counts, suspect/inaccessible/failed breakdown, and emits the
delivery manifest for Agents 1/2/3/8/10/11.

Emits evidence/p_agent4_ocr_progress_register_2026-12-03.json
admitted_records=0.
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "evidence" / "p_agent4_no_text_layer_review_register_2026-12-02.json"
IDX = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
OUT = ROOT / "evidence" / "p_agent4_ocr_progress_register_2026-12-03.json"


def main():
    reg_docs = json.loads(REG.read_text())["documents"]
    idx = json.loads(IDX.read_text())
    docs = idx["documents"]

    reg_shas = {d["sha256"] for d in reg_docs}
    statuses = Counter(d.get("status", "pending") for d in docs.values())
    pending = len(reg_docs) - len(docs)

    # per-document suspect tally
    suspect_docs = [cid for cid, v in docs.items() if v.get("suspect_pages")]
    page_count_mismatch = [cid for cid, v in docs.items()
                           if v.get("page_count_mismatch")]
    inaccessible = [cid for cid, v in docs.items()
                    if v.get("status") in ("missing_payload", "sha_mismatch")]
    failed = [cid for cid, v in docs.items()
              if v.get("status") in ("error",) or
              any(p.get("error") for p in v.get("pages", []))]

    # class breakdown of completed work
    class_done = Counter()
    for v in docs.values():
        if v.get("status") == "done":
            class_done[v.get("document_class")] += 1

    unique_payloads_done = len({
        v.get("payload_sha256") for v in docs.values()
        if v.get("status") == "done" and v.get("payload_sha256")})

    out = {
        "artifact": "p_agent4_ocr_progress_register",
        "generated": "2026-12-03", "agent": 4,
        "inventory": {
            "register_documents": len(reg_docs),
            "unique_payload_sha256": len(reg_shas),
            "duplicate_payload_groups":
                len(reg_docs) - len(reg_shas),
        },
        "index_documents": len(docs),
        "pending_documents": pending,
        "status_counts": dict(statuses),
        "done_by_class": dict(class_done),
        "unique_payloads_completed": unique_payloads_done,
        "suspect_documents": len(suspect_docs),
        "page_count_mismatch_documents": len(page_count_mismatch),
        "inaccessible_documents": len(inaccessible),
        "failed_documents": len(failed),
        "engine": idx.get("engine"),
        "engine_sig": idx.get("engine_sig"),
        "reconcile_note": "738 register docs dedup to 720 unique payloads; "
                          "duplicate_of entries preserve all capture_ids "
                          "via duplicate_capture_ids.",
        "agent_packages": {
            "agent_1": ["p_agent4_app_ca_conflict_join_2026-12-03.json",
                        "p_agent4_p355_triggering_events_2026-12-03.json",
                        "p_agent4_app_ca_event_timeline_2026-12-03.json",
                        "p_agent4_p355_resolution_evidence_2026-12-03.json",
                        "p_agent4_ca_evidence_ledger_2026-12-03.json",
                        "p_agent4_suspension_resumption_ledger_2026-12-03.json",
                        "p_agent4_ca_verification_pass_2026-12-03.json",
                        "p_agent4_ocr_ca_candidates_2026-12-03.json",
                        "p_agent4_merger_structured_evidence_2026-12-03.json"],
            "agent_2": ["captures/p_agent4_agent2_ocr_handoff_2026-12-03/"],
            "agent_3": ["p_agent4_app_ca_event_timeline_2026-12-03.json",
                        "p_agent4_ca_evidence_ledger_2026-12-03.json",
                        "p_agent4_suspension_resumption_ledger_2026-12-03.json",
                        "p_agent4_ocr_ca_candidates_2026-12-03.json",
                        "p_agent4_merger_structured_evidence_2026-12-03.json"],
            "agent_8": ["p_agent4_app_ca_event_timeline_2026-12-03.json",
                        "p_agent4_app_ca_conflict_join_2026-12-03.json",
                        "p_agent4_ca_verification_pass_2026-12-03.json",
                        "p_agent4_ca_evidence_ledger_2026-12-03.json",
                        "p_agent4_ocr_ca_candidates_2026-12-03.json",
                        "p_agent4_coverage_zeuton_join_2026-12-02.json"],
            "agent_10": ["p_agent4_ocr_738_index_2026-12-03.json (suspect_pages)",
                         "p_agent4_bs_ad_audit_2026-12-03.json",
                         "p_agent4_ratio_review_notes_2026-12-03.json",
                         "p_agent4_p355_triggering_events_2026-12-03.json"],
            "agent_11": ["test_p_agent4_ocr_integrity.py",
                         "p_agent4_ocr_738_index_2026-12-03.json",
                         "p_agent4_merger_structured_evidence_2026-12-03.json",
                         "p_agent4_ca_verification_pass_2026-12-03.json",
                         "p_agent4_bs_ad_audit_2026-12-03.json",
                         "p_agent4_p355_resolution_evidence_2026-12-03.json",
                         "p_agent4_app_ca_conflict_join_2026-12-03.json",
                         "p_agent4_app_ca_event_timeline_2026-12-03.json",
                         "p_agent4_p355_triggering_events_2026-12-03.json",
                         "p_agent4_ratio_review_notes_2026-12-03.json"],
        },
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("index_documents", "pending_documents",
                       "status_counts", "done_by_class",
                       "unique_payloads_completed", "suspect_documents")},
                     indent=1))


if __name__ == "__main__":
    main()
