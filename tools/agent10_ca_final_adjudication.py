#!/usr/bin/env python3
"""Agent 10 — final CA event adjudication for the 667 restricted
records.

Consumes Agent 4 @ebe74cb6 (fed2ba11 successor): app-CA PDF recovery
(724 filePaths), OCR register, p355 triggering-events rollups,
ratio review notes. Does NOT redo OCR — reads Agent 4's OCR page
text read-only and verifies payload hashes against local PDFs.

Per restricted record it produces an adjudication tier:

  PRIMARY_DOC_VERIFIED      — notice PDF sha256-verified AND OCR
                              text present AND declared amounts
                              corroborated by extracted text
  PRIMARY_DOC_HELD_PENDING_OCR — PDF verified, OCR not yet done
  PRIMARY_DOC_HELD_OCR_NO_CORROBORATION — OCR done but extracted
                              text does not corroborate declared
                              amounts/dates
  DECLARED_ONLY             — no document payload held locally

Merger adjudication: NIMB swap-ratio ambiguity review and
missing-OCR-vs-absent-information reconciliation for the 38 merger
docs. Everything remains UNVERIFIED_OCR_REVIEW /
DECLARED_UNATTESTED — no clearance is inferred.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys_path_added = False
import sys
sys.path.insert(0, str(ROOT / "tools"))
import agent10_ca_primary_recovery as rec  # noqa: E402

WS = ROOT / "evidence" / "agent10_ca_workspace"
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
ADMITTED = 0

BS_DATE = rec.BS_DATE
WORD_BS = rec.WORD_BS
month_name_to_num = rec.month_name_to_num

PCT = re.compile(r"([0-9०-९][0-9०-९\.]*)\s*(?:प्रतिशत|%|percent)",
                 re.I)
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_doc_facts(pages: dict[int, str]):
    """Dates + percent amounts + book-close/effective keywords from
    OCR text (Agent 4 output, read-only)."""
    dates = rec.extract_doc_dates(pages)
    pcts = []
    book_close = False
    effective = False
    for pno in sorted(pages):
        for line in pages[pno].splitlines():
            for m in PCT.finditer(line):
                pcts.append({"page": pno,
                             "value": m.group(1).translate(DEV_DIGITS),
                             "raw": line.strip()[:120]})
            if re.search(r"बही बन्द|बही बंद|book close|रिकोर्ड",
                         line, re.I):
                book_close = True
            if re.search(r"कारोबार.*(?:सुरू|प्रभावी|लागू)|"
                         r"ex.date|effective", line, re.I):
                effective = True
    return {"dates": dates, "percents": pcts,
            "book_close_mentioned": book_close,
            "effective_mentioned": effective}


def amounts_corroborate(facts, amounts: dict):
    """Check declared cashDividend/bonusShare/rightShare appear as
    percentages in OCR text (tolerant: value match within 0.01)."""
    vals = set()
    for v in (amounts or {}).values():
        if isinstance(v, (int, float)) and v:
            vals.add(round(float(v), 2))
    if not vals:
        return "NO_DECLARED_AMOUNTS"
    found = set()
    for p in facts["percents"]:
        try:
            found.add(round(float(p["value"]), 2))
        except ValueError:
            pass
    hits = vals & found
    if hits == vals:
        return "AMOUNTS_CORROBORATED"
    if hits:
        return "PARTIAL_AMOUNTS_CORROBORATED"
    return "AMOUNTS_NOT_FOUND_IN_OCR"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--appca-pdf-root", required=True,
                    help="p_agent4_app_ca_docs_2026-12-03 dir")
    ap.add_argument("--appca-ocr-root", required=True,
                    help="p_agent4_ocr_app_ca_2026-10-03 OCR dir")
    ap.add_argument("--merger-pdf-root", default="",
                    help="merger docs recovered dir (optional)")
    args = ap.parse_args()

    trig = json.loads((WS / "p_agent4_p355_triggering_events"
                       "_2026-12-03.json").read_text())
    docs_idx = json.loads((WS / "p_agent4_app_ca_docs_index"
                           "_2026-12-03.json").read_text())
    ocr_reg = json.loads((WS / "p_agent4_app_ca_ocr_register"
                          "_2026-12-03.json").read_text())

    # filePath -> docs-index record (prefer entries that carry a
    # fetched payload; the index contains duplicate fetch attempts
    # where JPEG bodies were initially rejected)
    fp_map = {}
    for r in docs_idx["records"]:
        fp = r["filePath"]
        if r.get("sha256") or fp not in fp_map:
            fp_map[fp] = r
    # sha256 -> capture_id / ocr dir
    sha_to_cap = {}
    for d in ocr_reg["documents"]:
        sha_to_cap[d["sha256"]] = d["capture_id"]

    pdf_root = Path(args.appca_pdf_root)
    ocr_root = Path(args.appca_ocr_root)

    # ---------- per-document adjudication ----------
    doc_verdicts = {}
    pdf_hash_cache = {}

    def doc_status(sha: str, fname: str = ""):
        key = sha + "|" + fname
        if key in doc_verdicts:
            return doc_verdicts[key]
        cap = sha_to_cap.get(sha)
        # filename comes from the docs index (may be .jpg/.jpeg,
        # not always .pdf)
        pdf = pdf_root / (fname or f"{sha[:16]}.pdf")
        pdf_ok = pdf.exists() and sha256_file(pdf) == sha
        ocr_dir = ocr_root / (cap or f"appca-{sha[:16]}")
        pages = {}
        if ocr_dir.is_dir():
            for tf in sorted(ocr_dir.glob("page-*.txt")):
                pno = int(re.search(r"(\d+)", tf.name).group(1))
                pages[pno] = tf.read_text(encoding="utf-8",
                                          errors="replace")
        if not pdf_ok:
            st = "PDF_MISSING_OR_HASH_MISMATCH"
        elif not pages:
            st = "PDF_VERIFIED_OCR_PENDING"
        else:
            st = "PDF_VERIFIED_OCR_DONE"
        doc_verdicts[key] = {"status": st, "capture_id": cap,
                             "pdf": str(pdf), "pages": pages}
        return doc_verdicts[key]

    # ---------- per-record adjudication ----------
    rec_rows = []
    tier_counts = Counter()
    doc_tier_counts = Counter()
    for r in trig["records"]:
        ev_docs = []
        best = "DECLARED_ONLY"
        any_pdf = False
        any_ocr = False
        any_corr = False
        any_held = False
        for ev in r.get("triggering_events", []):
            for doc in ev.get("documents", []):
                fp = doc.get("filePath")
                rec_idx = fp_map.get(fp)
                sha = (rec_idx or {}).get("sha256")
                fname = (rec_idx or {}).get("file") or ""
                if not sha:
                    ev_docs.append({"filePath": fp,
                                    "status": "NO_INDEX_ENTRY"})
                    continue
                st = doc_status(sha, fname)
                entry = {"filePath": fp, "sha256": sha,
                         "capture_id": st["capture_id"],
                         "status": st["status"]}
                if st["status"] == "PDF_VERIFIED_OCR_DONE":
                    any_ocr = True
                    facts = extract_doc_facts(st["pages"])
                    amt = amounts_corroborate(
                        facts, (ev.get("amounts") or {}))
                    entry["amount_corroboration"] = amt
                    entry["n_dates"] = len(facts["dates"])
                    entry["book_close_mentioned"] = \
                        facts["book_close_mentioned"]
                    if amt == "AMOUNTS_CORROBORATED":
                        any_corr = True
                elif st["status"] == "PDF_VERIFIED_OCR_PENDING":
                    any_pdf = True
                elif st["status"] == "PDF_MISSING_OR_HASH_MISMATCH":
                    pass
                else:
                    any_held = True
                ev_docs.append(entry)
        if any_corr:
            best = "PRIMARY_DOC_VERIFIED"
        elif any_ocr:
            best = "PRIMARY_DOC_HELD_OCR_NO_CORROBORATION"
        elif any_pdf:
            best = "PRIMARY_DOC_HELD_PENDING_OCR"
        elif any_held:
            best = "DECLARED_DOC_HELD_UNINDEXED"
        tier_counts[best] += 1
        rec_rows.append({
            "date": r["date"], "symbol": r["symbol"],
            "security_id": r["security_id"],
            "match_class": r.get("match_class"),
            "n_triggering_events": len(r.get("triggering_events",
                                             [])),
            "adjudication": best,
            "documents": json.dumps(ev_docs, ensure_ascii=False),
            "admitted_records": ADMITTED,
        })

    # ---------- merger adjudication ----------
    merger_rows = []
    rec_art = json.loads((EVID / "agent10_ca_primary_recovery"
                          f"_{STAMP}.json").read_text())
    for row in rec_art["merger_recovery"]["rows"]:
        nid = row["news_id"]
        ocr_dir = WS / "merger_ocr" / nid
        n_pages = len(list(ocr_dir.glob("page-*.txt"))) \
            if ocr_dir.is_dir() else 0
        has_ocr_text = n_pages > 0
        merger_rows.append({
            "news_id": nid, "symbol": row["symbol"],
            "predecessors": row["predecessors"],
            "stage": row["stage"],
            "ocr_pages_present": n_pages,
            "dates_extracted": row["dates_extracted"],
            "ratios_extracted": row["ratios_extracted"],
            "classification": (
                "OCR_TEXT_PRESENT_DATES_EXTRACTED"
                if has_ocr_text and row["dates_extracted"]
                else "OCR_TEXT_PRESENT_NO_DATES_FOUND"
                if has_ocr_text
                else "OCR_TEXT_MISSING"),
            "admitted_records": ADMITTED,
        })
    mr_counts = Counter(m["classification"] for m in merger_rows)

    # NIMB ratio ambiguity review — pull context lines
    nimib_ctx = []
    for p in sorted((WS / "merger_ocr" / "56523").glob("page-*.txt")):
        lines = p.read_text(encoding="utf-8",
                            errors="replace").splitlines()
        for i, ln in enumerate(lines):
            if "अनुपात" in ln or "स्वाप" in ln:
                nimib_ctx.append({"page": p.name, "line": i + 1,
                                  "context": "\n".join(
                                      lines[max(0, i - 3):i + 4])})

    report = {
        "artifact": "agent10_ca_final_adjudication",
        "generated": STAMP, "agent": 10,
        "task": "final CA event adjudication for 667 restricted "
                "records",
        "upstream": {"agent4_head": "ebe74cb6",
                     "note": "fed2ba11 successor; OCR consumed "
                             "read-only, not duplicated"},
        "adjudication_tiers": dict(tier_counts),
        "records": rec_rows,
        "merger_reconciliation": {
            "counts": dict(mr_counts),
            "rows": merger_rows,
        },
        "nimb_ratio_review": {
            "contexts": nimib_ctx,
            "note": "swap ratio candidate १:०.१० from doc 56523; "
                    "requires image-level verification — flagged "
                    "AMBIGUOUS pending human review",
        },
        "verification_status": "UNVERIFIED_OCR_REVIEW",
        "admitted_records": ADMITTED,
    }
    (EVID / f"agent10_ca_adjudication_{STAMP}.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False))
    with open(EVID / f"agent10_ca_adjudication_{STAMP}.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rec_rows[0].keys()))
        w.writeheader()
        w.writerows(rec_rows)
    with open(EVID / f"agent10_ca_merger_reconciliation_{STAMP}.csv",
              "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(merger_rows[0].keys()))
        w.writeheader()
        w.writerows(merger_rows)
    print(json.dumps({"tiers": dict(tier_counts),
                      "merger": dict(mr_counts),
                      "nimb_contexts": len(nimib_ctx)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
