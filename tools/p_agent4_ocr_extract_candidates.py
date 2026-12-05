#!/usr/bin/env python3
"""Agent-4 OCR-recovery T03: structured extraction candidates from OCR text.

For every OCR'd page of the 738-document batch, emit candidate numeric
observations: lines containing digit-bearing tokens (Arabic or Devanagari
digits, comma/decimal grouped). Each candidate carries document identity,
page, line number, raw recognized text, normalized digit string, OCR mean
confidence and verification_status=UNVERIFIED_EXTRACTION_CANDIDATE.

No metric names are asserted — label association requires review.
Missing values are never filled. admitted_records=0.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_ocr_738_2026-12-03"
INDEX = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
OUT = ROOT / "evidence" / "p_agent4_ocr_extraction_candidates_2026-12-03.json"

DEV = "०१२३४५६७८९"
TRANS = str.maketrans(DEV, "0123456789")
NUM_RE = re.compile(r"\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+\.\d+|\d{4,}")


def main():
    idx = json.loads(INDEX.read_text()) if INDEX.exists() else {"documents": {}}
    docs_out = {}
    total = 0
    for cid, rec in idx.get("documents", {}).items():
        if rec.get("status") != "done":
            continue
        cands = []
        for p in rec.get("pages", []):
            tf = p.get("text_file")
            if not tf:
                continue
            path = ROOT / tf
            try:
                lines = path.read_text(errors="replace").splitlines()
            except OSError:
                continue
            for ln, line in enumerate(lines, 1):
                norm = line.translate(TRANS)
                if not NUM_RE.search(norm):
                    continue
                cands.append({
                    "page": p["page"], "line": ln,
                    "raw_text": line.strip()[:300],
                    "normalized_text": norm.strip()[:300],
                    "numbers": NUM_RE.findall(norm)[:20],
                    "mean_conf": p.get("mean_conf"),
                    "verification_status":
                        "UNVERIFIED_EXTRACTION_CANDIDATE",
                })
        if cands:
            docs_out[cid] = {
                "symbol": rec.get("symbol"),
                "document_class": rec.get("document_class"),
                "source_url": rec.get("source_url"),
                "register_sha256": rec.get("register_sha256"),
                "candidate_count": len(cands),
                "candidates": cands[:500],
            }
            total += len(cands)
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_ocr_extraction_candidates",
        "generated": "2026-12-03", "agent": 4, "task": "T03",
        "note": "numeric candidates only; no metric labels asserted; OCR text is unverified",
        "admitted_records": 0,
        "documents": docs_out,
        "total_candidates": total,
    }, indent=1, ensure_ascii=False))
    print("docs", len(docs_out), "candidates", total)


if __name__ == "__main__":
    main()
