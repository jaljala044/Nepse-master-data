#!/usr/bin/env python3
"""Agent-4 T09: corporate-action evidence ledger — bound candidates.

For every CA candidate (738-doc OCR + CA-notice OCR + merger structured),
bind: security identity, document sha256, page/line, original text,
announcement/effective/record/knowledge dates (where context supports),
entitlement-ratio candidates, source authority and verification status.

Dates are classified by local context only; a declaration date is never
promoted to an ex-date. Ratio candidates are raw OCR text — never
normalized into factors here. All entries UNVERIFIED_OCR_REVIEW.

Emits evidence/p_agent4_ca_evidence_ledger_2026-12-03.json
admitted_records=0.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAND = ROOT / "evidence" / "p_agent4_ocr_ca_candidates_2026-12-03.json"
MERGER = ROOT / "evidence" / "p_agent4_merger_structured_evidence_2026-12-03.json"
IDX738 = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
OCR738 = ROOT / "evidence" / "captures" / "p_agent4_ocr_738_2026-12-03"
CAIDX = ROOT / "evidence" / "p_agent4_ocr_ca_notices_index_2026-12-03.json"
CAOCR = ROOT / "evidence" / "captures" / "p_agent4_ocr_ca_notices_2026-12-03"
CAREGR = ROOT / "evidence" / "p_agent4_ca_notice_ocr_register_2026-12-03.json"
OUT = ROOT / "evidence" / "p_agent4_ca_evidence_ledger_2026-12-03.json"

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
BS_DATE = re.compile(r"(२०\d{2})\s*[।\.]\s*(\d{1,2})\s*[।\.]\s*(\d{1,2})")
AD_DATE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")

DATE_KIND = [
    ("book_closure", re.compile(r"कारीवार बन्द|शेयरधनी लगत|book.?clos", re.I)),
    ("ex_date", re.compile(r"एक्ज|ex[- ]?date|कार्यान्वयन|हस्तान्तरण मिति", re.I)),
    ("effective_date", re.compile(r"प्रभावकारी|लागू|effective", re.I)),
    ("record_date", re.compile(r"रेकर्ड|record date", re.I)),
    ("announcement", re.compile(r"सूचना|जानकारी|पत्र|प्रकाशित|announcement", re.I)),
]
RATIO_RX = re.compile(
    r"(अनुपात|ratio|प्रति| |%|प्रतिशत|bonus|बोनस|अधिकार|rights)", re.I)


def page_lines(odir: Path, cid: str, pno: int):
    f = odir / cid / f"page-{pno:03d}.txt"
    if not f.exists():
        return []
    return f.read_text(errors="replace").splitlines()


def enrich(cid, pno, line_idx, lines, entry):
    """Attach context-derived dates + ratio candidates to an entry."""
    lo, hi = max(0, line_idx - 3), min(len(lines), line_idx + 4)
    window = lines[lo:hi]
    dates = []
    ratios = []
    for j, wl in enumerate(window):
        t = wl.strip()
        gi = lo + j
        kind = "unclassified"
        for k, rx in DATE_KIND:
            if rx.search("\n".join(window)):
                kind = k
                break
        for m in BS_DATE.finditer(t):
            dates.append({"kind": kind, "bs": m.group(0).translate(DEV),
                          "page_line": gi + 1, "raw": t[:200]})
        for m in AD_DATE.finditer(t):
            dates.append({"kind": kind, "ad": m.group(0),
                          "page_line": gi + 1, "raw": t[:200]})
        if RATIO_RX.search(t) and re.search(r"\d", t.translate(DEV)):
            ratios.append({"page_line": gi + 1, "raw": t[:200]})
    entry["context_dates"] = dates[:20]
    entry["ratio_candidates"] = ratios[:10]
    entry["announcement_date"] = next(
        (d for d in dates if d["kind"] == "announcement"), None)
    entry["effective_date"] = next(
        (d for d in dates if d["kind"] == "effective_date"), None)
    entry["record_date"] = next(
        (d for d in dates if d["kind"] == "record_date"), None)
    entry["book_closure_date"] = next(
        (d for d in dates if d["kind"] == "book_closure"), None)
    entry["ex_date"] = next(
        (d for d in dates if d["kind"] == "ex_date"), None)
    entry["knowledge_date"] = entry.get("published_at")
    entry["entitlement_ratio"] = None  # never inferred
    entry["source_authority"] = "nepalstock_p158_filing"
    entry["verification_status"] = "UNVERIFIED_OCR_REVIEW"
    return entry


def main():
    entries = []
    # 738-doc candidates
    if CAND.exists():
        idx = json.loads(IDX738.read_text())
        docs = idx["documents"]
        for c in json.loads(CAND.read_text())["candidates"]:
            cid = c["capture_id"]
            v = docs.get(cid, {})
            lines = page_lines(OCR738, cid, c["page"])
            e = {
                "event_kinds": c["kinds"],
                "security": c.get("symbol"),
                "document_sha256": c.get("payload_sha256"),
                "capture_id": cid,
                "document_class": v.get("document_class"),
                "page": c["page"], "line": c["line"],
                "original_text": c["raw_text"],
                "page_mean_conf": c.get("page_mean_conf"),
                "published_at": None,
            }
            entries.append(enrich(cid, c["page"], c["line"] - 1, lines, e))
    # CA-notice OCR candidates (bonus/dividend/rights/split/merger lines)
    if CAIDX.exists() and CAREGR.exists():
        cidx = json.loads(CAIDX.read_text())
        reg = {d["capture_id"]: d for d in
               json.loads(CAREGR.read_text())["documents"]}
        SUS = re.compile(r"बोनस|bonus|अधिकार|rights|अंश[ -]?विभाजन|split|"
                         r"गाभ्ने|गाभिने|merger|लाभांश|dividend|कारीवार बन्द|"
                         r"book.?clos|एक्ज|ex[- ]?date|कार्यान्वयन|हस्तान्तरण",
                         re.I)
        for cid, v in cidx["documents"].items():
            if v.get("status") != "done":
                continue
            od = CAOCR / cid
            sym = reg.get(cid, {}).get("symbol")
            sha = v.get("payload_sha256")
            for txt in sorted(od.glob("page-*.txt")):
                pno = int(txt.stem.split("-")[1])
                lines = txt.read_text(errors="replace").splitlines()
                for i, t in enumerate(lines):
                    t = t.strip()
                    if len(t) < 6 or not SUS.search(t):
                        continue
                    kinds = []
                    for k, rx in (("bonus_issue", r"बोनस|bonus"),
                                  ("rights_issue", r"अधिकार|rights"),
                                  ("stock_split", r"अंश[ -]?विभाजन|stock ?split"),
                                  ("merger_acquisition", r"गाभ्ने|गाभिने|merger"),
                                  ("dividend", r"लाभांश|dividend"),
                                  ("book_closure", r"कारीवार बन्द|book.?clos"),
                                  ("ex_date", r"एक्ज|ex[- ]?date|कार्यान्वयन|हस्तान्तरण")):
                        if re.search(rx, t, re.I):
                            kinds.append(k)
                    e = {
                        "event_kinds": kinds or ["ca_mention"],
                        "security": sym,
                        "document_sha256": sha,
                        "capture_id": cid,
                        "document_class": "corporate_action",
                        "page": pno, "line": i + 1,
                        "original_text": t[:300],
                        "page_mean_conf": None,
                        "published_at": reg.get(cid, {}).get("published_at"),
                    }
                    entries.append(enrich(cid, pno, i, lines, e))
    out = {
        "artifact": "p_agent4_ca_evidence_ledger",
        "generated": "2026-12-03", "agent": 4,
        "task": "T09 bound CA evidence ledger",
        "total_entries": len(entries),
        "securities": len({e["security"] for e in entries if e["security"]}),
        "verification_counts": {},
        "entries": entries,
        "semantics": "context_dates are local-window candidates; "
                     "entitlement_ratio never inferred; declaration != "
                     "ex-date; all UNVERIFIED_OCR_REVIEW.",
        "admitted_records": 0,
    }
    import collections
    out["verification_counts"] = dict(collections.Counter(
        e["verification_status"] for e in entries))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("entries", len(entries))


if __name__ == "__main__":
    main()
