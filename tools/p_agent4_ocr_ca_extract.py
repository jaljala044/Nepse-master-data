#!/usr/bin/env python3
"""Agent-4 OCR integrity round: corporate-action candidate extraction.

Scans every completed page-level OCR text derivative under
evidence/captures/p_agent4_ocr_738_2026-12-03/ for corporate-action
signals: bonus, rights, splits, mergers, book closure, ex-dates,
trading suspensions/resumptions and identity changes.

Each candidate carries document identity (capture_id + payload sha256),
page, line, original OCR text, page mean confidence and an explicit
UNVERIFIED_OCR_REVIEW status. OCR text is never factual certification.

Emits evidence/p_agent4_ocr_ca_candidates_2026-12-03.json
admitted_records=0.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDX = ROOT / "evidence" / "p_agent4_ocr_738_index_2026-12-03.json"
OCRDIR = ROOT / "evidence" / "captures" / "p_agent4_ocr_738_2026-12-03"
OUT = ROOT / "evidence" / "p_agent4_ocr_ca_candidates_2026-12-03.json"

DEV = str.maketrans("०१२३४५६७८९", "0123456789")

CA_PATTERNS = [
    ("bonus_issue", re.compile(
        r"बोनस|बोनस शेयर|अतिरिक्त (?:शेयर|स configurable)|bonus (?:share|issue)|"
        r"bonus\s+shares?", re.I)),
    ("rights_issue", re.compile(
        r"अधिकार (?:प्रस्ताव|ईश्यू|शेयर)|rights? (?:issue|share)|"
        r"अधिमान्य"
        r"", re.I)),
    ("stock_split", re.compile(
        r"अंश[ -]?विभाजन|स्टक स्प्लिट|stock ?split|"
        r"face value.{0,40}(घट|बढ|split|reduc)", re.I)),
    ("merger_acquisition", re.compile(
        r"गाभ्ने|गाभिने|मर्जर|merger|कम्पनी.{0,20}अधिग्रहण", re.I)),
    ("book_closure", re.compile(
        r"कारीवार बन्द|शेयरधनी लगत|book.?clos", re.I)),
    ("ex_date", re.compile(
        r"एक्ज|ex[- ]?date|कार्यान्वयन मिति|हस्तान्तरण मिति|"
        r"सूची transferable", re.I)),
    ("trading_suspension", re.compile(
        r"कारोबार रोक्का|रोक्का|निलम्बन|निलम्बित|suspend", re.I)),
    ("trading_resumption", re.compile(
        r"पुनः.{0,15}(कारोबार|व्यापार|प्रारम्भ)|resum", re.I)),
    ("identity_change", re.compile(
        r"\bनाम\b.{0,10}परिवर्तन|नयाँ नाम|name change|पूर्व नाम", re.I)),
    ("dividend", re.compile(
        r"लाभांश|benefit anniversary|dividend|लाभांश", re.I)),
]

NUM_RX = re.compile(r"\d")


def main():
    global IDX, OCRDIR, OUT
    if "--index" in sys.argv:
        IDX = Path(sys.argv[sys.argv.index("--index") + 1])
    if "--ocrdir" in sys.argv:
        OCRDIR = Path(sys.argv[sys.argv.index("--ocrdir") + 1])
    if "--out" in sys.argv:
        OUT = Path(sys.argv[sys.argv.index("--out") + 1])
    idx = json.loads(IDX.read_text())
    docs = idx["documents"]
    candidates = []
    docs_scanned = 0
    seen_payloads = set()
    payload_dupes_skipped = 0
    suppressed = {}
    for cid, v in sorted(docs.items()):
        if v.get("status") != "done":
            continue
        # raced-duplicate guard: multiple capture_ids can share one
        # payload sha256 when shards overlapped; emit candidates only
        # for the first capture_id per payload so downstream observers
        # never see the same document twice
        ps = v.get("payload_sha256")
        if ps:
            if ps in seen_payloads:
                payload_dupes_skipped += 1
                suppressed.setdefault(ps, []).append(cid)
                continue
            seen_payloads.add(ps)
        docs_scanned += 1
        od = OCRDIR / cid
        for txt in sorted(od.glob("page-*.txt")):
            pno = int(txt.stem.split("-")[1])
            conf = None
            cf = Path(str(txt).replace(".txt", ".conf"))
            if cf.exists():
                try:
                    conf = float(cf.read_text().strip())
                except ValueError:
                    pass
            for i, line in enumerate(
                    txt.read_text(errors="replace").splitlines()):
                t = line.strip()
                if len(t) < 6:
                    continue
                kinds = [k for k, rx in CA_PATTERNS if rx.search(t)]
                # branch-network merges are not corporate mergers
                if "merger_acquisition" in kinds and "शाखा" in t \
                        and not re.search(r"लिमिटेड|Limited|कम्पनी", t):
                    kinds.remove("merger_acquisition")
                if not kinds:
                    continue
                nums = re.findall(r"\d[\d,।.]*", t.translate(DEV))
                candidates.append({
                    "capture_id": cid,
                    "symbol": v.get("symbol"),
                    "document_class": v.get("document_class"),
                    "payload_sha256": v.get("payload_sha256"),
                    "page": pno, "line": i + 1,
                    "kinds": kinds,
                    "raw_text": t[:300],
                    "numbers_seen": nums[:8],
                    "page_mean_conf": conf,
                    "verification_status": "UNVERIFIED_OCR_REVIEW",
                })
    out = {
        "artifact": "p_agent4_ocr_ca_candidates",
        "generated": "2026-12-03", "agent": 4,
        "task": "OCR integrity round T05: CA candidate extraction",
        "docs_scanned": docs_scanned,
        "payload_dupes_skipped": payload_dupes_skipped,
        "suppressed_capture_ids_by_payload": suppressed,
        "dedup_rule": "lexically-first capture_id per payload_sha256 "
                      "(sorted order — deterministic across input order "
                      "and checkpoint resumes); suppressed capture_ids "
                      "preserved above for provenance",
        "total_candidates": len(candidates),
        "admitted_records": 0,
        "note": "Candidates only — declaration is not ex-date proof; "
                "OCR text requires human verification before any factor.",
        "candidates": candidates,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    import collections
    print("docs", docs_scanned, "candidates", len(candidates),
          collections.Counter(k for c in candidates for k in c["kinds"]).most_common())


if __name__ == "__main__":
    main()
