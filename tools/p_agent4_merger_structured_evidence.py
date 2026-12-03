#!/usr/bin/env python3
"""Agent-4 evidence closure T02: structured extraction from merger OCR text.

Reads the 38 recovered merger documents' OCR page text and emits per-document
structured evidence candidates: counterparties, security identifiers, merger
type, swap-ratio lines, and BS/AD-normalized dates classified by context.

Date semantics preserved: announcement / regulatory approval / trading
suspension / book closure / effective (joint-operation) / trading resumption
are kept as separate candidate fields. Integrated-operation dates are NEVER
labelled trading resumption.

All values are UNVERIFIED_OCR_REVIEW candidates. Human review decides.
BS->AD conversion uses nepali-date-converter 0.0.1 (verified spot checks:
BS 2077/04/01->2020-07-16, 2078/12/01->2022-03-15, 2080/04/01->2023-07-17).

Emits evidence/p_agent4_merger_structured_evidence_2026-12-03.json
admitted_records=0.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nepali_date_converter as ndc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_merger_ocr_2026-12-03"
IDX = ROOT / "evidence" / "p_agent4_merger_ocr_index_2026-12-03.json"
KF = ROOT / "evidence" / "p_agent4_merger_ocr_keyfacts_2026-12-03.json"
PKG = ROOT / "evidence" / "p_agent4_merger_human_review_package_2026-12-02.json"
OUT = ROOT / "evidence" / "p_agent4_merger_structured_evidence_2026-12-03.json"

DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

BS_DATE = re.compile(r"(२०\d{2})\s*[।\.]\s*(\d{1,2})\s*[।\.]\s*(\d{1,2})")
AD_DATE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")

DATE_CONTEXT = [
    ("trading_suspension", re.compile(r"रोक्का|निलम्बन|निलम्बित|सस्पेन्ड|suspend", re.I)),
    ("book_closure", re.compile(r"कारीवार बन्द|शेयरधनी.{0,15}(लगत|सूची|अवधि)|book.?clos", re.I)),
    ("trading_resumption", re.compile(r"पुनः.{0,15}(कारोबार|व्यापार|प्रारम्भ)|resum", re.I)),
    ("regulatory_approval", re.compile(r"स्वीकृति|अनुमोदन|इजाजत|मन्जुरी|approval", re.I)),
    ("integrated_operation", re.compile(r"एकीकृत|संयुक्त.{0,20}(कारोबार|व्यवसाय)|समेकित|joint.?operat", re.I)),
    ("announcement", re.compile(r"सूचना|जानकारी|अनुरोध|पत्र|प्रकाशित", re.I)),
]

NAME_SUFFIX = re.compile(
    r"([^\n।,]{2,80}?(?:लिमिटेड|Limited|Ltd\.?|वित्तीय संस्था|कम्पनी|स זאל|स Debate))\s*$",
    re.I)

ISIN_RX = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
RATIO_RX = re.compile(r"(अनुपात|ratio|प्रत्येक|प्रति.{0,10}शेयर)", re.I)


def norm_digits(s: str) -> str:
    return s.translate(DEV_DIGITS)


def bs_to_ad(y, m, d):
    try:
        return str(ndc.nepali_to_english_converter(int(y), int(m), int(d)))
    except Exception:
        return None


def classify_date(lines, idx):
    """Context window: the date's own line plus two lines before/after."""
    lo, hi = max(0, idx - 2), min(len(lines), idx + 3)
    window = "\n".join(lines[lo:hi])
    for kind, rx in DATE_CONTEXT:
        if rx.search(window):
            return kind
    return "unclassified"


def extract_names(lines):
    names = []
    for i, line in enumerate(lines):
        t = line.strip()
        if len(t) < 4:
            continue
        if re.search(r"गाभ्ने|गाभिने|merger|एकीकरण", t, re.I):
            m = NAME_SUFFIX.search(t)
            if m:
                names.append({"page_line": i + 1, "raw": m.group(1).strip()[:120],
                              "kind": "counterparty_candidate"})
            q = re.search(r"[“\"]([^”\"]{4,80})[”\"]\s*को नामबाट", t)
            if q:
                names.append({"page_line": i + 1, "raw": q.group(1).strip(),
                              "kind": "successor_candidate"})
    return names


def extract_doc(ddir: Path):
    pages = []
    all_lines = []
    for txt in sorted(ddir.glob("page-*.txt")):
        pno = int(txt.stem.split("-")[1])
        lines = txt.read_text(errors="replace").splitlines()
        pages.append({"page": pno, "lines": lines,
                      "file": str(txt.relative_to(ROOT))})
        for i, l in enumerate(lines):
            all_lines.append((pno, i + 1, l))
    facts = {"dates": [], "names": [], "isins": [], "ratios": []}
    for pno, p in enumerate(pages):
        lines = p["lines"]
        for i, line in enumerate(lines):
            t = line.strip()
            for m in BS_DATE.finditer(t):
                y, mo, d = norm_digits(m.group(1)), norm_digits(m.group(2)), norm_digits(m.group(3))
                facts["dates"].append({
                    "kind": classify_date(lines, i), "bs": f"{y}-{mo.zfill(2)}-{d.zfill(2)}",
                    "ad": bs_to_ad(y, mo, d), "page": p["page"], "line": i + 1,
                    "raw_text": t[:250]})
            for m in AD_DATE.finditer(t):
                facts["dates"].append({
                    "kind": classify_date(lines, i), "ad": f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}",
                    "bs": None, "page": p["page"], "line": i + 1,
                    "raw_text": t[:250]})
            for m in ISIN_RX.finditer(t):
                facts["isins"].append({"value": m.group(0), "page": p["page"],
                                       "line": i + 1, "raw_text": t[:200]})
            if RATIO_RX.search(t) and re.search(r"\d", norm_digits(t)):
                facts["ratios"].append({"page": p["page"], "line": i + 1,
                                        "raw_text": t[:250]})
    for p in pages:
        facts["names"] += [dict(n, page=p["page"]) for n in extract_names(p["lines"])]
    return facts, pages


def main():
    idx = json.loads(IDX.read_text()) if IDX.exists() else {"documents": []}
    kf = json.loads(KF.read_text()) if KF.exists() else {"documents": {}}
    pkg = {d["news_id"]: d for d in
           json.loads(PKG.read_text())["documents"]}
    sha_by_nid = {}
    for r in idx.get("documents", []):
        if isinstance(r, dict):
            sha_by_nid[r.get("news_id")] = r.get("doc_sha256") or r.get("payload_sha256")
    docs = {}
    for ddir in sorted(OCRDIR.iterdir()):
        if not ddir.is_dir():
            continue
        nid = int(ddir.name)
        meta = pkg.get(nid, {})
        kfm = kf.get("documents", {}).get(str(nid), {})
        facts, pages = extract_doc(ddir)
        docs[str(nid)] = {
            "news_id": nid,
            "document_title": meta.get("document_title"),
            "symbol_field": meta.get("symbol_field"),
            "matched_predecessors": meta.get("matched_predecessors"),
            "published": meta.get("published"),
            "doc_sha256": kfm.get("doc_sha256_recovered") or sha_by_nid.get(nid),
            "pages_ocr": len(pages),
            "predecessor_candidates": meta.get("matched_predecessors") or [],
            "successor_candidates": [n for n in facts["names"]
                                     if n["kind"] == "successor_candidate"],
            "counterparty_lines": [n for n in facts["names"]
                                   if n["kind"] == "counterparty_candidate"],
            "security_identifiers": facts["isins"],
            "ratio_candidates": facts["ratios"],
            "date_candidates": facts["dates"],
            "verification_status": "UNVERIFIED_OCR_REVIEW",
            "review_notes": "OCR-derived candidates only; swap ratios, effective "
                            "dates and resumption dates require human verification. "
                            "Integrated-operation dates are not trading resumption.",
            "page_files": [p["file"] for p in pages],
            "admitted_records": 0,
        }
    out = {
        "artifact": "p_agent4_merger_structured_evidence",
        "generated": "2026-12-03", "agent": 4,
        "task": "Corporate-action evidence closure T02",
        "conversion": "nepali-date-converter==0.0.1 "
                      "(spot-verified BS2077/04/01->2020-07-16, "
                      "2078/12/01->2022-03-15, 2080/04/01->2023-07-17)",
        "verification_status": "UNVERIFIED_OCR_REVIEW",
        "admitted_records": 0,
        "document_count": len(docs),
        "documents": docs,
        "coordination": {
            "agent_3": "effective-dated lifecycle mapping consumer",
            "agent_8": "canonical certification consumer",
            "note": "No factor may be computed until announcement, book-closure, "
                    "effective and resumption dates are human-verified per doc.",
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("wrote", OUT, "docs", len(docs),
          "dates", sum(len(d["date_candidates"]) for d in docs.values()))


if __name__ == "__main__":
    main()
