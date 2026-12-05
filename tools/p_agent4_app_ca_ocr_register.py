#!/usr/bin/env python3
"""Agent-4: build the OCR register for fetched app-CA notice PDFs.

Reads evidence/p_agent4_app_ca_docs_index_2026-12-03.json (fetch ledger
output) and emits evidence/p_agent4_app_ca_ocr_register_2026-12-03.json
in the schema consumed by p_agent4_ocr_batch_generic.py
(--register/--tag app_ca).

local_path is relative to the repo parent dir (BASE), matching the
p158 register convention. capture_id = appca-<sha256[:16]> so payload
dedup stays sha-bound. admitted_records=0.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
IDX = EV / "p_agent4_app_ca_docs_index_2026-12-03.json"
OUT = EV / "p_agent4_app_ca_ocr_register_2026-12-03.json"
REPO_DIR = ROOT.name  # e.g. md-ocr


def main():
    idx = json.loads(IDX.read_text())
    # ledger may contain retry lines; last record per filePath wins
    latest = {}
    for r in idx["records"]:
        latest[r.get("filePath")] = r
    docs = []
    skipped = []
    for r in latest.values():
        sha = r.get("sha256")
        if not sha:
            skipped.append({"filePath": r.get("filePath"),
                            "status": r.get("status"),
                            "error": r.get("error")})
            continue
        cid = f"appca-{sha[:16]}"
        syms = r.get("symbols") or []
        docs.append({
            "capture_id": cid,
            "symbol": syms[0] if len(syms) == 1 else "|".join(syms),
            "symbols": syms,
            "isin": None,
            "document_class": "corporate_action",
            "source_url": r.get("source_url"),
            "filename": r.get("file"),
            "sha256": sha,
            "byte_size": r.get("bytes"),
            "published_at": r.get("submittedDate"),
            "fetched_at": r.get("fetched_at"),
            "pages": None,
            "text_layer": "unknown_pending_ocr",
            "required_for": "P355 CA conflict resolution (Agent 1)",
            "local_path": f"{REPO_DIR}/evidence/captures/"
                          f"p_agent4_app_ca_docs_2026-12-03/{r['file']}",
            "application_ids": r.get("application_ids"),
            "kinds": r.get("kinds"),
            "referenced_by": [[s, "p355_restricted"] for s in syms],
            "admitted_records": 0,
        })
    out = {
        "artifact": "p_agent4_app_ca_ocr_register",
        "generated": "2026-12-03", "agent": 4,
        "task": "OCR register for P355-restricted-symbol CA PDFs",
        "documents": docs,
        "skipped_fetches": skipped,
        "totals": {"documents": len(docs),
                   "skipped": len(skipped),
                   "unique_payloads": len({d["sha256"] for d in docs})},
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out["totals"], indent=1))


if __name__ == "__main__":
    main()
