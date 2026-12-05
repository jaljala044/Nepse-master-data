#!/usr/bin/env python3
"""Agent-4 evidence closure T04: record-level CA group reassessment.

Reassessment of the 540 deduplicated (symbol, BS-FY) acquisition groups
against ORIGINAL held evidence — the 252 unique P158 corporate-action
notice payloads already acquired (not the 738 OCR queue).

For each held notice payload:
  - verify payload sha256 against the group record
  - extract text layer via pypdf (image-only -> needs_ocr, not guessed)
  - mine BS/AD dates near bonus/rights/dividend/book-closure/ex-date
    keywords, preserving page + raw text
  - classify per group:
      EFFECTIVE_DATE_CANDIDATE_FOUND_REVIEW  (date evidence located)
      DECLARATION_HELD_EFFECTIVE_UNVERIFIED  (unchanged)
      NO_EVIDENCE_HELD / DISCOVERY_ONLY      (unchanged)
      NEEDS_OCR                              (payload has no text layer)

A declaration is never treated as ex-date proof. Found dates are
candidates for human review — no adjustment factor is computed here.

Emits evidence/p_agent4_ca_group_reassessment_2026-12-03.json
admitted_records=0.
"""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent
GROUPS = ROOT / "evidence" / "p_agent4_ca_acquisition_group_resolution_2026-12-03.json"
PAYLOADS = (BASE / "Nepse-master-data" / "evidence" / "captures"
            / "p158_nepse_filing_2026-12-01" / "acquisition" / "payloads")
OUT = ROOT / "evidence" / "p_agent4_ca_group_reassessment_2026-12-03.json"
CA_OCRDIR = (ROOT / "evidence" / "captures"
             / "p_agent4_ocr_ca_notices_2026-12-03")
CA_OCRIDX = (ROOT / "evidence"
             / "p_agent4_ocr_ca_notices_index_2026-12-03.json")

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
BS_DATE = re.compile(r"(२०\d{2})[।\.,/\s]+(\d{1,2})[।\.,/\s]+(\d{1,2})")
AD_DATE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")

CTX = [
    ("book_closure", re.compile(r"कारीवार बन्द|शेयरधनी लगत|book.?clos", re.I)),
    ("ex_date", re.compile(r"एक्ज|ex[- ]?date|कार्यान्वयन|हस्तान्तरण मिति", re.I)),
    ("effective_date", re.compile(r"प्रभावकारी|कार्यान्वयन मिति|लागू|effective", re.I)),
    ("trading_suspension", re.compile(r"कारोबार रोक्का|रोक्का|निलम्बन|suspend", re.I)),
    ("bonus_declaration", re.compile(r"बोनस|bonus", re.I)),
    ("rights_declaration", re.compile(r"अधिकार|rights", re.I)),
    ("dividend_declaration", re.compile(r"लाभांश|dividend", re.I)),
]


def payload_path(sha: str) -> Path:
    return PAYLOADS / f"content-{sha[:24]}.bin"


def extract_text(path: Path, max_pages: int = 40):
    try:
        from pypdf import PdfReader
        r = PdfReader(str(path))
        pages = []
        for i, p in enumerate(r.pages[:max_pages]):
            try:
                pages.append(p.extract_text() or "")
            except Exception:
                pages.append("")
        return pages
    except Exception:
        return []


def classify_window(lines, idx):
    lo, hi = max(0, idx - 2), min(len(lines), idx + 3)
    w = "\n".join(lines[lo:hi])
    for kind, rx in CTX:
        if rx.search(w):
            return kind
    return "unclassified"


def main():
    groups_doc = json.loads(GROUPS.read_text())
    groups = groups_doc["groups"]

    # unique notice shas across all groups
    notice_shas = {}
    for g in groups.values():
        for n in g.get("held_ca_notices_for_symbol", []):
            notice_shas.setdefault(n["sha256"], []).append(
                (g["symbol"], g["bs_fy"]))

    text_cache = {}
    notice_results = {}
    oidx = (json.loads(CA_OCRIDX.read_text())
            if CA_OCRIDX.exists() else {"documents": {}})
    for sha, refs in notice_shas.items():
        p = payload_path(sha)
        rec = {"sha256": sha, "payload_exists": p.exists(),
               "referenced_by": sorted(set(refs))[:50],
               "n_refs": len(refs)}
        if not p.exists():
            rec["status"] = "payload_missing"
        else:
            actual = hashlib.sha256(p.read_bytes()).hexdigest()
            rec["payload_sha256_verified"] = (actual == sha)
            pages = extract_text(p)
            full = "\n".join(pages)
            rec["text_chars"] = len(full.strip())
            rec["pages_with_text"] = sum(1 for x in pages if x.strip())
            # fall back to Agent-4 Tesseract OCR output when the embedded
            # text layer is custom-font mojibake or absent
            ocr_cid = f"ca-{sha[:16]}"
            ocr_pages = []
            odoc = oidx.get("documents", {}).get(ocr_cid, {})
            if odoc.get("status") == "done":
                od = CA_OCRDIR / ocr_cid
                for txt in sorted(od.glob("page-*.txt")):
                    ocr_pages.append(txt.read_text(errors="replace"))
            ocr_full = "\n".join(ocr_pages).strip()
            rec["ocr_pages"] = len(ocr_pages)
            rec["ocr_text_chars"] = len(ocr_full)
            if len(ocr_full) > len(full.strip()):
                pages, full = ocr_pages, ocr_full
                rec["text_source"] = "tesseract_ocr"
            else:
                rec["text_source"] = "pypdf_text_layer"
            usable = full.strip()
            if len(usable) < 200:
                rec["status"] = "needs_ocr"
            else:
                rec["status"] = "text_extracted"
                cands = []
                for pi, ptxt in enumerate(pages):
                    lines = ptxt.splitlines()
                    for i, line in enumerate(lines):
                        t = line.strip()
                        if len(t) < 6:
                            continue
                        hits = []
                        for m in BS_DATE.finditer(t):
                            hits.append(("bs", m.group(0)))
                        for m in AD_DATE.finditer(t):
                            hits.append(("ad", m.group(0)))
                        if not hits:
                            continue
                        kind = classify_window(lines, i)
                        for fmt, raw in hits:
                            cands.append({"kind": kind, "date_raw": raw,
                                          "date_fmt": fmt, "page": pi + 1,
                                          "line": i + 1,
                                          "text_source": rec["text_source"],
                                          "raw_text": t[:250]})
                rec["date_candidates"] = cands[:200]
                rec["n_date_candidates"] = len(cands)
                # FY-linkage: which fiscal years does this notice itself
                # mention? (BS 20xx and AD 20xx year tokens in text)
                bs_years = {int(m.group(0).translate(DEV))
                            for m in re.finditer(r"२०\d{2}", usable)}
                ad_years = {int(y) for y in
                            re.findall(r"\b20\d{2}\b", usable)}
                rec["mentioned_bs_years"] = sorted(bs_years)
                rec["mentioned_ad_years"] = sorted(ad_years)
        notice_results[sha] = rec
        text_cache[sha] = rec

    # per-group reassessment — FY-gated: a notice only supplies evidence
    # for a (symbol, FY) group when the notice text itself references
    # that fiscal year (BS year token or AD equivalent, BS-57)
    fy_re = re.compile(r"(20\d{2})\s*/\s*(\d{2,4})")
    new_groups = {}
    class_counts = Counter()
    for key, g in groups.items():
        g2 = dict(g)
        found = []
        needs_ocr = False
        fy_unlinked = 0
        m = fy_re.search(g.get("bs_fy") or "")
        if m:
            bs_a = int(m.group(1))
            bs_b = int(m.group(2))
            if bs_b < 100:
                bs_b += 2000
            fy_bs = {bs_a, bs_b}
            fy_ad = {y - 57 for y in fy_bs}
        else:
            fy_bs, fy_ad = set(), set()
        for n in g.get("held_ca_notices_for_symbol", []):
            r = notice_results.get(n["sha256"])
            if not r:
                continue
            if r["status"] == "needs_ocr":
                needs_ocr = True
            linked = (not fy_bs
                      or bool(set(r.get("mentioned_bs_years", [])) & fy_bs)
                      or bool(set(r.get("mentioned_ad_years", [])) & fy_ad))
            if not linked:
                fy_unlinked += 1
                continue
            for c in r.get("date_candidates", []):
                if c["kind"] in ("book_closure", "ex_date",
                                 "effective_date", "trading_suspension",
                                 "trading_resumption"):
                    found.append({"notice_sha256": n["sha256"],
                                  "capture_id": n.get("capture_id"),
                                  "published_at": n.get("published_at"),
                                  **c})
        g2["fy_unlinked_notices"] = fy_unlinked
        if found:
            g2["reassessment"] = "EFFECTIVE_DATE_CANDIDATE_FOUND_REVIEW"
            g2["date_evidence"] = found[:50]
        elif needs_ocr:
            g2["reassessment"] = "NEEDS_OCR"
        else:
            g2["reassessment"] = g.get("classification")
        new_groups[key] = g2
        class_counts[g2["reassessment"]] += 1

    out = {
        "artifact": "p_agent4_ca_group_reassessment",
        "generated": "2026-12-03", "agent": 4,
        "task": "T04 record-level CA certification reassessment",
        "inputs": {"groups": str(GROUPS.name),
                   "payloads_dir": str(PAYLOADS)},
        "totals": {
            "groups": len(new_groups),
            "unique_notices": len(notice_results),
            "notices_text_extracted": sum(
                1 for r in notice_results.values()
                if r["status"] == "text_extracted"),
            "notices_needs_ocr": sum(
                1 for r in notice_results.values()
                if r["status"] == "needs_ocr"),
            "notices_payload_missing": sum(
                1 for r in notice_results.values()
                if r["status"] == "payload_missing"),
            "reassessment_counts": dict(class_counts),
            "groups_with_date_candidates": sum(
                1 for g in new_groups.values() if g.get("date_evidence")),
        },
        "notice_results": notice_results,
        "groups": new_groups,
        "semantics": "date candidates are UNVERIFIED; declaration != ex-date; "
                     "no adjustment factor computed; resolved acquisition "
                     "group != authenticated event.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out["totals"], indent=1))


if __name__ == "__main__":
    main()
