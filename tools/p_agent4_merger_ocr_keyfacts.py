#!/usr/bin/env python3
"""Agent-4 OCR-recovery T02: key-fact extraction from merger OCR text.

Extracts candidate key facts per document: swap ratios, merger/effective
(joint-operation) dates, trading suspension/resumption, book closure,
regulatory approvals — each with page/line/text reference.

All facts are UNVERIFIED_OCR_REVIEW candidates; human review decides.
Emits evidence/p_agent4_merger_ocr_keyfacts_2026-12-03.json.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_merger_ocr_2026-12-03"
IDX = ROOT / "evidence" / "p_agent4_merger_ocr_index_2026-12-03.json"
PKG = ROOT / "evidence" / "p_agent4_merger_human_review_package_2026-12-02.json"
OUT = ROOT / "evidence" / "p_agent4_merger_ocr_keyfacts_2026-12-03.json"

PATTERNS = [
    ("swap_ratio", re.compile(r"(स्वाप अनुपात|अनुपात|Swap Ratio|swap ratio)", re.I)),
    ("joint_operation", re.compile(r"(एकीकृत|संयुक्त).{0,40}(कारोबार|व्यवसाय|कारोबwier)", re.I)),
    ("effective_date", re.compile(r"मिति[^\n]{0,40}(देखि|गते|देखि)", re.I)),
    ("suspension", re.compile(r"(कारोबार रोक्का|रोक्का|निलम्बन|निलम्बित|suspend)", re.I)),
    ("book_closure", re.compile(r"(शेयरधनी.{0,20}लगत|कारीवार बन्द|book.?clos)", re.I)),
    ("regulatory_approval", re.compile(r"(स्वीकृति|अनुमोदन|अन्तिम स्वीकृति|approval)", re.I)),
    ("merger_agreement", re.compile(r"(मर्जर|गाभ्ने|गाभिने|merger)", re.I)),
]


def main():
    pkg = {doc["news_id"]: doc for doc in
           json.loads(PKG.read_text())["documents"]}
    idx = json.loads(IDX.read_text()) if IDX.exists() else {"documents": []}
    sha_by_nid = {r["news_id"]: r.get("doc_sha256")
                  for r in idx.get("documents", [])}
    docs = {}
    for ddir in sorted(OCRDIR.iterdir()):
        if not ddir.is_dir():
            continue
        nid = int(ddir.name)
        meta = pkg.get(nid, {})
        facts = []
        for txt in sorted(ddir.glob("page-*.txt")):
            pno = int(txt.stem.split("-")[1])
            lines = txt.read_text(errors="replace").splitlines()
            for i, line in enumerate(lines):
                t = line.strip()
                if len(t) < 8:
                    continue
                for kind, rx in PATTERNS:
                    if rx.search(t):
                        facts.append({"kind": kind, "page": pno,
                                      "line": i + 1, "text": t[:250]})
                        break
        docs[str(nid)] = {
            "news_id": nid,
            "document_title": meta.get("document_title"),
            "matched_predecessors": meta.get("matched_predecessors"),
            "symbol_field": meta.get("symbol_field"),
            "published": meta.get("published"),
            "file_location": meta.get("filePath"),
            "doc_sha256_recovered": sha_by_nid.get(nid),
            "fact_count": len(facts),
            "facts": facts,
        }
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_merger_ocr_keyfacts",
        "generated": "2026-12-03", "agent": 4, "task": "T02",
        "verification_status": "UNVERIFIED_OCR_REVIEW — candidates require human verification against page images; not admitted evidence",
        "admitted_records": 0,
        "documents": docs,
    }, indent=1, ensure_ascii=False))
    n = sum(d["fact_count"] for d in docs.values())
    print("docs", len(docs), "facts", n)


if __name__ == "__main__":
    main()
