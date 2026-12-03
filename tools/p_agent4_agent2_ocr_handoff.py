#!/usr/bin/env python3
"""Agent-4 evidence closure T03: share completed Tesseract OCR with Agent 2.

Builds a drop-in worklist + pre-OCR'd text tree consumable by Agent 2's
``backend/extract_p158_ocr.py`` (PR #558 baseline b3a6c05a) WITHOUT requiring
Agent 2 to re-run OCR:

  python3 backend/extract_p158_ocr.py \
      --worklist <handoff>/worklist.json \
      --out <out>.jsonl \
      --ocr-root <handoff>/ocr_text

Agent 2's ``run_ocr`` short-circuits when ``ocr_result.json`` exists and
``ocr_text`` globs ``page_*.txt`` — so each doc dir here contains
``ocr_result.json`` (page_count + engine provenance) and ``page_NNN.txt``
copies of the committed Tesseract output.

Prioritization: annual_report (audited) first, then quarterly_statement,
newest published_at first — matching Agent 2's V69-V78 needs for
comparable-period net profit, revenue, assets, equity, debt, paid-up
capital, EPS and dividend/bonus fields. Period/unit/sanity gates remain
Agent 2's responsibility; nothing here is admitted evidence.

Outputs (under evidence/captures/p_agent4_agent2_ocr_handoff_2026-12-03/):
  worklist.json            - incremental; only docs OCR'd so far
  ocr_text/<capture_id>/   - page_NNN.txt + ocr_result.json
  handoff_index.json       - per-doc provenance + counts
admitted_records=0.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent
REG = ROOT / "evidence" / "p_agent4_no_text_layer_review_register_2026-12-02.json"
IDX = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_ocr_738_2026-12-03"
OUT = ROOT / "evidence" / "captures" / "p_agent4_agent2_ocr_handoff_2026-12-03"
TXTROOT = OUT / "ocr_text"

CLASS_PRIORITY = {"annual_report": 0, "quarterly_statement": 1}


def link_or_copy(src: Path, dst: Path):
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def main():
    reg = {d["capture_id"]: d for d in
           json.loads(REG.read_text())["documents"]}
    idx = json.loads(IDX.read_text())
    docs = idx["documents"]
    engine = idx.get("engine", {})

    done = [(cid, v) for cid, v in docs.items()
            if v.get("status") == "done" and cid in reg]
    # annual_report first, then quarterly_statement; newest published first
    done.sort(key=lambda kv: reg[kv[0]].get("published_at") or "",
              reverse=True)
    done.sort(key=lambda kv: CLASS_PRIORITY.get(
        kv[1].get("document_class"), 9))

    worklist, handoff_docs = [], {}
    for cid, v in done:
        r = reg[cid]
        payload = BASE / r["local_path"]
        if not payload.exists():
            continue
        od = OCRDIR / cid
        txts = sorted(od.glob("page-*.txt"))
        if not txts:
            continue
        tdir = TXTROOT / cid
        tdir.mkdir(parents=True, exist_ok=True)
        confs = []
        for i, t in enumerate(txts, 1):
            link_or_copy(t, tdir / f"page_{i:03d}.txt")
            cf = Path(str(t).replace(".txt", ".conf"))
            if cf.exists():
                try:
                    confs.append(float(cf.read_text().strip()))
                except ValueError:
                    pass
        (tdir / "ocr_result.json").write_text(json.dumps({
            "page_count": len(txts),
            "engine": "tesseract-5.3.4-nep+eng-psm4",
            "dpi": 200,
            "mean_conf": round(sum(confs) / len(confs), 3) if confs else None,
            "source": "agent4_local_ocr_unverified",
        }))
        worklist.append({
            "symbol": r.get("symbol"),
            "capture_id": cid,
            "isin": r.get("isin"),
            "fiscal_year": None,
            "effective_date": None,
            "sha256": r.get("sha256"),
            "byte_size": r.get("byte_size"),
            "payload_path": str(payload.resolve()),
            "classification": r.get("document_class"),
            "retrieved_at": r.get("fetched_at"),
            "published_at": r.get("published_at"),
            "ocr_provided": "agent4_tesseract_preocr",
        })
        handoff_docs[cid] = {
            "symbol": r.get("symbol"),
            "document_class": r.get("document_class"),
            "published_at": r.get("published_at"),
            "payload_sha256": v.get("payload_sha256"),
            "pages": v.get("pages_ocr'd", len(v.get("pages", []))),
            "mean_conf": (sum(p.get("mean_conf", 0) for p in
                              v.get("pages", []) if "mean_conf" in p)
                          / max(1, sum(1 for p in v.get("pages", [])
                                       if "mean_conf" in p))),
            "suspect_pages": v.get("suspect_pages"),
        }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "worklist.json").write_text(json.dumps(worklist, indent=1))
    summary = {
        "artifact": "p_agent4_agent2_ocr_handoff",
        "generated": "2026-12-03", "agent": 4,
        "consumer": "agent2 extract_p158_ocr.py (PR #558 @ b3a6c05a)",
        "producer_head": "see git HEAD",
        "engine": engine,
        "worklist_docs": len(worklist),
        "class_counts": {},
        "documents": handoff_docs,
        "usage": "python3 backend/extract_p158_ocr.py --worklist "
                 "<abs>/worklist.json --out <out>.jsonl "
                 "--ocr-root <abs>/ocr_text",
        "note": "Pre-OCR'd Tesseract text; Agent 2 period/unit/sanity gates "
                "still apply. UNVERIFIED research output.",
        "admitted_records": 0,
    }
    for w in worklist:
        c = w["classification"]
        summary["class_counts"][c] = summary["class_counts"].get(c, 0) + 1
    (OUT / "handoff_index.json").write_text(json.dumps(summary, indent=1))
    print("handoff docs:", len(worklist), summary["class_counts"])


if __name__ == "__main__":
    main()
