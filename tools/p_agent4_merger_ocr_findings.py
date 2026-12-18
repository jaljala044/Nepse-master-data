#!/usr/bin/env python3
"""Agent-4 OCR-recovery T02 findings extraction.

Scans OCR text derivatives of the re-acquired merger documents for
candidate merger facts: swap ratios, BS/AD dates, party names, approval
references. Every candidate is UNVERIFIED_OCR_REVIEW — OCR output is not
authenticated evidence; human review decides admission.

Emits evidence/p_agent4_merger_ocr_findings_2026-12-03.json.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_merger_ocr_2026-12-03"
IDX = ROOT / "evidence" / "p_agent4_merger_ocr_index_2026-12-03.json"
PKG = ROOT / "evidence" / "p_agent4_merger_human_review_package_2026-12-02.json"
OUT = ROOT / "evidence" / "p_agent4_merger_ocr_findings_2026-12-03.json"

DEV = "०१२३४५६७८९"
TRANS = str.maketrans(DEV, "0123456789")

DATE_RE = re.compile(r"(?:मिति|मितिः|मिति:)\s*([0-9०-९/\-\. ]{6,20})")
RATIO_RE = re.compile(r"(स्वाप|अनुपात|ratio)", re.I)
NUMRATIO_RE = re.compile(r"[0-9०-९]+\s*[:：.]\s*[0-9०-९.]+")
APPROVAL_RE = re.compile(r"(स्वीकृति|अनुमोदन|approval)", re.I)
SUSPEND_RE = re.compile(r"(निलम्बन|निलम्बित|सस्पेन्ड|suspend|पुनः प्रारम्भ|resume)", re.I)


def d(s):
    return s.translate(TRANS)


def main():
    pkg = {doc["news_id"]: doc for doc in
           json.loads(PKG.read_text())["documents"]}
    findings = {}
    for ddir in sorted(OCRDIR.iterdir()):
        if not ddir.is_dir():
            continue
        nid = int(ddir.name)
        meta = pkg.get(nid, {})
        pages = []
        for txt in sorted(ddir.glob("page-*.txt")):
            pno = int(txt.stem.split("-")[1])
            try:
                lines = txt.read_text(errors="replace").splitlines()
            except OSError:
                continue
            cands = []
            for i, line in enumerate(lines):
                t = line.strip()
                if not t:
                    continue
                if RATIO_RE.search(t) or NUMRATIO_RE.search(t):
                    cands.append({"kind": "ratio_candidate", "line": i + 1,
                                  "text": t[:200]})
                if DATE_RE.search(t):
                    cands.append({"kind": "date_candidate", "line": i + 1,
                                  "text": t[:200]})
                if APPROVAL_RE.search(t):
                    cands.append({"kind": "approval_candidate", "line": i + 1,
                                  "text": t[:200]})
                if SUSPEND_RE.search(t):
                    cands.append({"kind": "suspension_candidate", "line": i + 1,
                                  "text": t[:200]})
            if cands:
                pages.append({"page": pno, "candidates": cands})
        findings[nid] = {
            "news_id": nid,
            "document_title": meta.get("document_title"),
            "matched_predecessors": meta.get("matched_predecessors"),
            "symbol_field": meta.get("symbol_field"),
            "published": meta.get("published"),
            "doc_sha256_recovered": None,
            "pages_with_candidates": pages,
        }
    if IDX.exists():
        idx = json.loads(IDX.read_text())
        for rec in idx.get("documents", []):
            nid = rec.get("news_id")
            if nid in findings:
                findings[nid]["doc_sha256_recovered"] = rec.get("doc_sha256")
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_merger_ocr_findings",
        "generated": "2026-12-03", "agent": 4, "task": "T02",
        "verification_status": "UNVERIFIED_OCR_REVIEW — candidates require human verification; not admitted evidence",
        "admitted_records": 0,
        "documents": findings,
    }, indent=1, ensure_ascii=False))
    n_pages = sum(len(f["pages_with_candidates"]) for f in findings.values())
    n_cand = sum(len(p["candidates"]) for f in findings.values()
                 for p in f["pages_with_candidates"])
    print("docs", len(findings), "pages_with_candidates", n_pages,
          "candidates", n_cand)


if __name__ == "__main__":
    main()
