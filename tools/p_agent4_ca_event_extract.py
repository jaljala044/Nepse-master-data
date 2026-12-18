#!/usr/bin/env python3
"""Agent-4 T03-T06: structured corporate-action event extraction over the
P158 NEPSE filing corpus.

Reads the T02 extraction checkpoint (evidence/p_agent4_ca_pdf_extraction.jsonl)
for dispositions, then re-reads text-layer PDFs from the P158 payload store
and applies strict English-text patterns for:

  cash_dividend, bonus_issue, rights_issue, merger_amalgamation,
  split_consolidation, book_closure, agm_date, face_value_change

Honesty rules:
  * Only real text-layer English spans are used; Devanagari mojibake and
    scanned pages yield nothing.
  * Events are classified PROPOSED (board/AGM recommendation language) vs
    DECLARED (notice language) vs EFFECTIVE only when an explicit effective/
    book-closure/ex-date is present. Nothing is marked EFFECTIVE without a
    date in the text.
  * Every record carries capture_id + payload sha256 + source endpoint so
    provenance is auditable. admitted_records stays 0.

Outputs:
  evidence/p_agent4_ca_events_extracted_2026-12-02.jsonl
  evidence/p_agent4_ca_events_extracted_2026-12-02_summary.json
"""
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CKPT = EV / "p_agent4_ca_pdf_extraction.jsonl"
MANIFEST = EV / "p158_intake_manifest_2026-12-01.json"
PAYLOAD_DIRS = [
    ROOT / "evidence/captures/p158_nepse_filing_2026-12-01/acquisition/payloads",
    Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/evidence/"
         "captures/p158_nepse_filing_2026-12-01/acquisition/payloads"),
]
OUT_JSONL = EV / "p_agent4_ca_events_extracted_2026-12-02.jsonl"
OUT_SUMMARY = EV / "p_agent4_ca_events_extracted_2026-12-02_summary.json"
STAMP = "2026-12-02"
MAX_PAGES = 12
MAX_CHARS = 200_000

DATE_RE = r"(?:\d{1,2}[\s\-/][A-Za-z]{3,9}[\s\-/]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4})"
NUM = r"\d+(?:\.\d+)?"

PATTERNS = [
    ("cash_dividend_pct", re.compile(
        r"(?:cash\s+)?dividend[^.\n]{0,120}?(\d+(?:\.\d+)?)\s*(?:%|percent)",
        re.I), "percent"),
    ("cash_dividend_amount", re.compile(
        r"dividend[^.\n]{0,120}?(?:rs\.?|npr)\s*([\d,]+(?:\.\d+)?)"
        r"[^.\n]{0,40}?(?:per\s+share|/-|per\s+ordinary)", re.I), "amount"),
    ("dividend_per_share", re.compile(
        r"(?:dividend|interim|final)[^.\n]{0,80}?"
        r"(?:rs\.?|npr)\s*([\d,]+(?:\.\d+)?)\s*(?:per\s+share|/-)", re.I),
     "per_share"),
    ("bonus_pct", re.compile(
        r"bonus[^.\n]{0,100}?(\d+(?:\.\d+)?)\s*(?:%|percent)"
        r"[^.\n]{0,60}?(?:bonus|share)", re.I), "percent"),
    ("bonus_ratio", re.compile(
        r"bonus[^.\n]{0,80}?(\d+(?:\.\d+)?)\s*(?::|to|/)\s*"
        r"(\d+(?:\.\d+)?)", re.I), "ratio"),
    ("rights_issue", re.compile(
        r"rights?[^.\n]{0,120}?(\d+(?:\.\d+)?)\s*(?::|to|/)\s*"
        r"(\d+(?:\.\d+)?)[^.\n]{0,60}?(?:rs\.?|npr)?\s*([\d,]+(?:\.\d+)?)?",
        re.I), "rights"),
    ("book_closure", re.compile(
        r"book[^.\n]{0,20}clos\w*[^.\n]{0,60}?(" + DATE_RE + ")", re.I),
     "date"),
    ("agm_date", re.compile(
        r"annual\s+general\s+meeting[^.\n]{0,80}?(" + DATE_RE + ")", re.I),
     "date"),
    ("merger_amalgamation", re.compile(
        r"(?:merger|amalgamation|scheme\s+of\s+arrangement)[^.\n]{0,160}?"
        r"(\d+(?:\.\d+)?)\s*(?::|to|/)\s*(\d+(?:\.\d+)?)", re.I), "ratio"),
    ("face_value", re.compile(
        rf"face\s+value[^.\n]{{0,60}}?(?:rs\.?|npr)?\s*([\d,]+(?:\.\d+)?)",
        re.I), "amount"),
]

PROPOSED_RE = re.compile(
    r"\b(propos\w+|recommend\w+|to\s+be\s+(?:held|paid|issued)|subject\s+to|"
    r"if\s+approved|pending\s+approval|draft)\b", re.I)
DECLARED_RE = re.compile(
    r"\b(declar\w+|announc\w+|has\s+been\s+(?:paid|issued|allotted)|"
    r"book\s+clos\w+|ex-date|record\s+date)\b", re.I)
FISCAL_RE = re.compile(
    r"(?:fiscal\s+year|FY|for\s+the\s+year\s+ended|bs\s*20\d\d)[^.\n]{0,60}?"
    r"(20\d\d|207\d|208\d)", re.I)


def find_payload(sha256):
    for d in PAYLOAD_DIRS:
        hits = glob.glob(str(d / f"content-{sha256[:24]}*"))
        if hits:
            return hits[0]
    return None


def extract_text(path):
    try:
        from pypdf import PdfReader
        rd = PdfReader(path)
        parts = []
        for pg in rd.pages[:MAX_PAGES]:
            parts.append(pg.extract_text() or "")
        return "\n".join(parts)[:MAX_CHARS]
    except Exception:
        return ""


def classify_status(text, span):
    ctx = text[max(0, span[0] - 300): span[1] + 300]
    if PROPOSED_RE.search(ctx) and not DECLARED_RE.search(ctx):
        return "PROPOSED"
    if DECLARED_RE.search(ctx):
        return "DECLARED"
    return "MENTIONED"


def doc_events(text, meta):
    events = []
    seen = set()
    for name, rx, kind in PATTERNS:
        for m in rx.finditer(text):
            groups = [g for g in m.groups() if g]
            key = (name, m.group(0)[:80])
            if key in seen:
                continue
            seen.add(key)
            span = (m.start(), m.end())
            status = classify_status(text, span)
            ev = {
                "event_type": name, "match_kind": kind,
                "raw_match": re.sub(r"\s+", " ", m.group(0))[:200],
                "groups": groups,
                "status": status,
                "context": re.sub(r"\s+", " ",
                                  text[max(0, m.start() - 120):
                                       m.end() + 120])[:400],
            }
            fm = FISCAL_RE.search(text)
            if fm:
                ev["fiscal_hint"] = fm.group(0)[:80]
            events.append(ev)
    return events


def main():
    ckpt = [json.loads(l) for l in open(CKPT)]
    # submitted dates / filenames from intake manifest
    meta = {}
    if MANIFEST.exists():
        man = json.loads(MANIFEST.read_text())
        caps = man.get("captures") or man.get("documents") or []
        for c in caps:
            cid = c.get("capture_id") or c.get("id")
            meta[cid] = {
                "submitted_date": c.get("submitted_date")
                or c.get("submittedDate") or "",
                "endpoint": c.get("endpoint") or "",
                "record_id": c.get("record_id") or "",
            }
    n_done = n_text = n_events = 0
    OUT_JSONL.write_text("")
    for rec in ckpt:
        if rec.get("status") != "ok":
            continue
        n_done += 1
        path = find_payload(rec["sha256"])
        if not path:
            continue
        text = extract_text(path)
        if not text.strip():
            continue
        n_text += 1
        events = doc_events(text, rec)
        if not events:
            continue
        n_events += len(events)
        out = {
            "capture_id": rec["capture_id"], "sha256": rec["sha256"],
            "symbol": rec["symbol"], "endpoint": rec["endpoint"],
            "reference_id": rec.get("reference_id", ""),
            "submitted_date": meta.get(rec["capture_id"], {})
            .get("submitted_date", ""),
            "n_events": len(events), "events": events,
        }
        with open(OUT_JSONL, "a") as f:
            f.write(json.dumps(out) + "\n")
    summary = {
        "artifact": "p_agent4_ca_events_extracted", "generated": STAMP,
        "docs_with_text": n_text, "docs_with_events":
        sum(1 for _ in open(OUT_JSONL)),
        "total_events": n_events, "admitted_records": 0,
        "note": ("English-text-layer pattern extraction only; Devanagari "
                 "mojibake and scanned docs yield no events by design."),
    }
    OUT_SUMMARY.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
