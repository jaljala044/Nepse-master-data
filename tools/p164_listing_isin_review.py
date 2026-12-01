#!/usr/bin/env python3
"""P164 — primary-source listing & ISIN document review.

Read-only review of the P162 document-review queue entries classified
`listing_commencement` or `isin_identity`. For every target reference
the tool:

  1. re-verifies the payload SHA-256 (and byte size when recorded)
     against the P162 queue entry — a mismatch makes the document
     UNREADABLE_OR_INCOMPLETE, never reviewed-on-faith;
  2. extracts per-page text with pypdf;
  3. records page-level verbatim excerpts for listing / ISIN evidence
     patterns;
  4. assigns a deterministic evidence classification:

       DIRECT_PRIMARY_EVIDENCE      excerpt explicitly asserts the fact
       PARTIAL_PRIMARY_EVIDENCE     relevant mention, fact not established
       NO_RELEVANT_EVIDENCE         document parsed, nothing relevant
       AMBIGUOUS                    conflicting or unbindable evidence
       UNREADABLE_OR_INCOMPLETE     payload/text extraction failure
       NOT_REVIEWED                 reserved (unused by `review`)

Safety: this is document review, not admission or lifecycle
adjudication. No listing dates, ISINs, first-trading dates, symbol or
merger continuity are inferred. Document publication dates are kept
separate from event effective dates; dates are recorded verbatim
(Bikram Sambat formats are NOT converted). admitted_records=0.

Usage:
  python3 tools/p164_listing_isin_review.py review \
      --queue evidence/p162_document_review_queue.json \
      --acquisition-dir <p158 acquisition dir> \
      --out-dir evidence --stamp 2026-12-01
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p164.v1"
TARGET_CATEGORIES = ("listing_commencement", "isin_identity")
MAX_PAGES = 250
EXCERPT_LEN = 200
MAX_EXCERPTS = 8

# Evidence patterns per target category. Each hit records the page and
# a verbatim excerpt; labels feed the deterministic classifier.
EVIDENCE_PATTERNS = {
    "listing_commencement": [
        ("commencement_of_trading", re.compile(
            r"commencement of trading", re.I)),
        ("trading_commenced", re.compile(
            r"trading (?:has |was |were )?commenc", re.I)),
        ("were_listed", re.compile(r"were listed", re.I)),
        ("listed_on_exchange", re.compile(
            r"listed on (?:the )?(?:nepse|nepal stock exchange)", re.I)),
        ("securities_listed", re.compile(
            r"securities listed|shares? (?:of [\w .&()'-]+ )?listed", re.I)),
        ("listing_approval", re.compile(
            r"approved for listing|listing approved|in-principle", re.I)),
        ("floor_sheet", re.compile(r"floor ?sheet", re.I)),
        ("listing_of", re.compile(r"\blisting of\b", re.I)),
    ],
    "isin_identity": [
        ("isin_label", re.compile(r"\bISIN\b", re.I)),
        ("isin_full_name", re.compile(
            r"international securities identification", re.I)),
        ("isin_change", re.compile(
            r"(?:change|revis|new|updat|allot|assign)[^.\n]{0,40}"
            r"\bISIN\b|\bISIN\b[^.\n]{0,40}"
            r"(?:change|revis|new|updat|allot|assign)", re.I)),
        ("securities_identification", re.compile(
            r"securities identification number", re.I)),
    ],
}

# An ISIN is 12 chars: 2-letter country + 9 alnum + check digit.
ISIN_VALUE_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")

# Verbatim date candidates near an evidence hit. BS dates are recorded
# raw — never converted (P164 boundary).
DATE_NEAR_RE = re.compile(
    r"(?:w\.?\s?e\.?\s?f\.?|with effect from|effective(?:\s+from|"
    r"\s+date)?|\bon\b|dated|as on)\s+[^.]{0,40}?"
    r"(\d{4}/\d{1,2}/\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|"
    r"\d{1,2}\s+[A-Z][a-z]+\s+\d{4})",
    re.I)

# Patterns that DIRECTLY assert the target fact (vs generic relevance).
DIRECT_LABELS = {
    "listing_commencement": {
        "commencement_of_trading", "trading_commenced", "were_listed",
        "listed_on_exchange", "securities_listed",
    },
    "isin_identity": {"isin_label", "isin_full_name", "isin_change",
                      "securities_identification"},
}
# A dated listing statement upgrades PARTIAL -> DIRECT.

# Text-quality gate: some PDFs extract as printable but encoding-
# garbled text (custom font encodings without ToUnicode). Such text
# cannot be reliably searched, so it must not yield NO_RELEVANT or
# evidence hits — the document is UNREADABLE_OR_INCOMPLETE instead.
_COMMON_WORDS = frozenset(
    "the of and to in is for on that with as are was were be been "
    "this these those it its at by from or an have has had not but "
    "they you your we our he she his her".split())
_GARBLED_MIN_WORDS = 30
_GARBLED_MAX_DENSITY = 0.01


def _text_is_garbled(text: str) -> bool:
    words = re.findall(r"[a-z]{3,}", text.lower())
    if len(words) < _GARBLED_MIN_WORDS:
        return False
    density = sum(1 for w in words if w in _COMMON_WORDS) / len(words)
    return density < _GARBLED_MAX_DENSITY

CLASSIFICATIONS = (
    "DIRECT_PRIMARY_EVIDENCE", "PARTIAL_PRIMARY_EVIDENCE",
    "NO_RELEVANT_EVIDENCE", "AMBIGUOUS",
    "UNREADABLE_OR_INCOMPLETE", "NOT_REVIEWED",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path: Path):
    return json.loads(Path(path).read_text())


def _pdf_page_texts(path: Path):
    """Return (page_texts, truncated, error). page_texts[i] is the text
    of page i+1 ('' when extraction yields nothing)."""
    try:
        import pypdf
    except ImportError:
        return None, False, "pypdf_not_installed"
    try:
        reader = pypdf.PdfReader(str(path))
        n = len(reader.pages)
        truncated = n > MAX_PAGES
        texts = []
        for i, page in enumerate(reader.pages[:MAX_PAGES]):
            try:
                texts.append(page.extract_text() or "")
            except Exception:
                texts.append("")
        return texts, truncated, None
    except Exception as exc:  # corrupt / non-PDF payload
        return None, False, f"pdf_parse_error:{type(exc).__name__}"


def _excerpt(text: str, start: int, end: int) -> str:
    lo = max(0, start - 90)
    hi = min(len(text), end + 110)
    return " ".join(text[lo:hi].split())[:EXCERPT_LEN]


def _collect_evidence(category: str, page_texts: list[str]) -> list[dict]:
    hits = []
    patterns = EVIDENCE_PATTERNS.get(category, [])
    for pno, text in enumerate(page_texts, start=1):
        if not text:
            continue
        for label, rx in patterns:
            m = rx.search(text)
            if not m:
                continue
            excerpt = _excerpt(text, m.start(), m.end())
            # verbatim date candidates near the hit (all matches —
            # e.g. listing date AND trading-start date in one sentence)
            tail = text[m.end():m.end() + 200]
            dates = DATE_NEAR_RE.findall(tail)
            hits.append({
                "page": pno, "label": label, "keyword": m.group(0),
                "excerpt": excerpt,
                "effective_date_raw": dates[0] if dates else None,
                "event_dates": dates[:4],
            })
        if len(hits) >= MAX_EXCERPTS:
            break
    # de-duplicate identical (page,label) hits keeping first
    seen, out = set(), []
    for h in hits:
        key = (h["page"], h["label"])
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
    return out[:MAX_EXCERPTS]


def _classify(category: str, entry: dict, evidence: list[dict],
              isin_values: list[str], readable: bool) -> tuple[str, str]:
    """Return (classification, confidence). Deterministic rules — see
    docstring. Confidence describes certainty of the classification,
    not of the underlying fact."""
    if not readable:
        return "UNREADABLE_OR_INCOMPLETE", "none"
    if not evidence and not isin_values:
        return "NO_RELEVANT_EVIDENCE", "high"
    labels = {h["label"] for h in evidence}
    direct_labels = DIRECT_LABELS.get(category, set())
    has_direct_label = bool(labels & direct_labels)
    # a verbatim date attached to a DIRECT-assertion hit upgrades the
    # finding; dates near weak/contextual hits do not.
    dated_direct = any(
        h.get("effective_date_raw") and h["label"] in direct_labels
        for h in evidence)

    if category == "listing_commencement":
        if has_direct_label and dated_direct:
            return "DIRECT_PRIMARY_EVIDENCE", "high"
        if has_direct_label:
            # explicit listing statement but no event/effective date —
            # supports listed status, not commencement date.
            return "PARTIAL_PRIMARY_EVIDENCE", "medium"
        return "AMBIGUOUS", "low"
    # isin_identity
    if isin_values or "isin_change" in labels:
        if len(set(isin_values)) > 1:
            return "AMBIGUOUS", "low"
        return "DIRECT_PRIMARY_EVIDENCE", "high"
    if has_direct_label:
        return "PARTIAL_PRIMARY_EVIDENCE", "medium"
    return "AMBIGUOUS", "low"


def _unresolved_questions(category: str, classification: str,
                          evidence: list[dict], isin_values: list[str]
                          ) -> list[str]:
    q = []
    if classification == "NO_RELEVANT_EVIDENCE":
        if category == "listing_commencement":
            q.append("This document contains no listing/commencement "
                     "statement; searched full extracted text for "
                     "listing, commencement-of-trading, floor-sheet and "
                     "listing-approval patterns.")
        else:
            q.append("This document contains no ISIN identifier or "
                     "ISIN-labelled statement; searched full extracted "
                     "text for ISIN labels, ISIN-formatted values and "
                     "identification-number phrasing.")
    elif classification == "PARTIAL_PRIMARY_EVIDENCE":
        if category == "listing_commencement":
            q.append("Document asserts a listing-related fact but no "
                     "commencement/first-trading effective date; "
                     "NEPSE listing record or commencement circular "
                     "still required.")
        else:
            q.append("ISIN mentioned without a bound ISIN value or "
                     "assignment/change statement; official ISIN "
                     "allocation record still required.")
    elif classification == "AMBIGUOUS":
        q.append("Evidence is conflicting or cannot be bound to the "
                 "security; manual review of the original PDF required.")
    elif classification == "UNREADABLE_OR_INCOMPLETE":
        q.append("Document could not be opened or text-extracted; "
                 "re-acquire or OCR before review.")
    elif classification == "DIRECT_PRIMARY_EVIDENCE":
        if category == "listing_commencement":
            q.append("Corroborate the stated date against NEPSE "
                     "official listing records before any lifecycle "
                     "use.")
        else:
            q.append("Corroborate the ISIN value against the official "
                     "NEPSE/security-master record before any identity "
                     "use.")
    return q


def review_entry(entry: dict, acquisition_dir: Path) -> dict:
    """Review one P162 queue entry. Deterministic; read-only."""
    rid = entry.get("reference_id")
    category = entry.get("classification")
    md = entry.get("document_metadata") or {}
    rel = entry.get("raw_path")
    payload = acquisition_dir / rel if rel else None

    rec = {
        "reference_id": rid,
        "capture_id": entry.get("capture_id"),
        "symbol": entry.get("symbol"),
        "symbol_basis": "queue_metadata",
        "target_category": category,
        "document_sha256": entry.get("sha256"),
        "document_type": {
            "endpoint": entry.get("endpoint"),
            "report_type": md.get("report_type"),
            "news_type": md.get("news_type"),
            "document_type": md.get("document_type"),
        },
        "document_date": md.get("submitted_date")
        or entry.get("submitted_date"),
        "effective_date": None,
        "effective_date_basis": None,
        "event_date_candidates": [],
        "issuing_authority":
            "not_stated_in_extracted_text (NEPSE filing; issuer per "
            "symbol metadata only)",
        "payload_present": False,
        "payload_hash_verified": False,
        "pages": 0,
        "pages_truncated": False,
        "evidence": [],
        "isin_values_found": [],
        "classification": "NOT_REVIEWED",
        "confidence": "none",
        "supports_fact": [],
        "review_status": "not_reviewed",
        "unresolved_questions": [],
        "notes": [],
    }

    # --- integrity gate: never review bytes that fail verification ---
    if payload is None or not payload.is_file():
        rec["classification"] = "UNREADABLE_OR_INCOMPLETE"
        rec["confidence"] = "none"
        rec["notes"].append("payload_missing")
        rec["review_status"] = "reviewed"
        rec["unresolved_questions"] = _unresolved_questions(
            category, "UNREADABLE_OR_INCOMPLETE", [], [])
        return rec
    rec["payload_present"] = True
    actual_sha = _sha256_file(payload)
    rec["payload_hash_verified"] = actual_sha == rec["document_sha256"]
    size_ok = True
    if entry.get("byte_size") is not None:
        size_ok = payload.stat().st_size == entry["byte_size"]
    if not rec["payload_hash_verified"] or not size_ok:
        rec["classification"] = "UNREADABLE_OR_INCOMPLETE"
        rec["confidence"] = "none"
        rec["notes"].append(
            "payload_hash_mismatch" if not rec["payload_hash_verified"]
            else "payload_size_mismatch")
        rec["review_status"] = "reviewed"
        rec["unresolved_questions"] = _unresolved_questions(
            category, "UNREADABLE_OR_INCOMPLETE", [], [])
        return rec

    # --- extract + evidence scan ---
    texts, truncated, err = _pdf_page_texts(payload)
    if err or texts is None:
        rec["classification"] = "UNREADABLE_OR_INCOMPLETE"
        rec["confidence"] = "none"
        rec["notes"].append(err or "no_text")
        rec["review_status"] = "reviewed"
        rec["unresolved_questions"] = _unresolved_questions(
            category, "UNREADABLE_OR_INCOMPLETE", [], [])
        return rec
    rec["pages"] = len(texts)
    rec["pages_truncated"] = truncated
    full_text = "\n".join(texts)
    if not full_text.strip():
        rec["classification"] = "UNREADABLE_OR_INCOMPLETE"
        rec["confidence"] = "none"
        rec["notes"].append("no_extractable_text")
        rec["review_status"] = "reviewed"
        rec["unresolved_questions"] = _unresolved_questions(
            category, "UNREADABLE_OR_INCOMPLETE", [], [])
        return rec
    if _text_is_garbled(full_text):
        rec["classification"] = "UNREADABLE_OR_INCOMPLETE"
        rec["confidence"] = "none"
        rec["notes"].append("garbled_text_encoding")
        rec["review_status"] = "reviewed"
        rec["unresolved_questions"] = _unresolved_questions(
            category, "UNREADABLE_OR_INCOMPLETE", [], [])
        return rec

    if rec["symbol"] and rec["symbol"].upper() in full_text.upper():
        rec["symbol_basis"] = "document_text"

    evidence = _collect_evidence(category, texts)
    rec["evidence"] = evidence
    # all verbatim event-date candidates across evidence hits, deduped
    # in order of appearance — listing date and trading-start date are
    # distinct facts and both are preserved.
    cands = []
    for h in evidence:
        for d in h.get("event_dates", []):
            if d not in cands:
                cands.append(d)
    rec["event_date_candidates"] = cands[:8]
    isin_values = sorted(set(ISIN_VALUE_RE.findall(full_text)))
    rec["isin_values_found"] = isin_values

    cls, conf = _classify(category, rec, evidence, isin_values,
                          readable=True)
    rec["classification"] = cls
    rec["confidence"] = conf
    rec["review_status"] = "reviewed"

    # effective date: verbatim candidate near a DIRECT-assertion hit
    # first, then any dated hit; never calendar-converted.
    direct = DIRECT_LABELS.get(category, set())
    for pool in (direct, None):
        for h in evidence:
            if h.get("effective_date_raw") and (
                    pool is None or h["label"] in pool):
                rec["effective_date"] = h["effective_date_raw"]
                rec["effective_date_basis"] = (
                    f"verbatim_from_pdf_page_{h['page']}_"
                    f"{h['label']}_context; calendar unconverted")
                break
        if rec["effective_date"]:
            break

    # supports_fact: conservative labels only
    facts = set()
    if category == "listing_commencement":
        labels = {h["label"] for h in evidence}
        if labels & {"commencement_of_trading", "trading_commenced",
                     "were_listed"}:
            facts.add("listing_or_commencement_statement")
        if labels & {"listed_on_exchange", "securities_listed"}:
            facts.add("listed_status_statement")
        if rec["effective_date"]:
            facts.add("event_date_candidate")
    else:
        if isin_values:
            facts.add("isin_value_present")
        if "isin_change" in {h["label"] for h in evidence}:
            facts.add("isin_change_mentioned")
        if "isin_label" in {h["label"] for h in evidence}:
            facts.add("isin_labelled_statement")
    rec["supports_fact"] = sorted(facts)
    rec["unresolved_questions"] = _unresolved_questions(
        category, cls, evidence, isin_values)
    return rec


def run_review(queue_path: Path, acquisition_dir: Path,
               stamp: str | None = None) -> dict:
    queue = _load(queue_path)
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    targets = [e for e in queue.get("entries", [])
               if e.get("classification") in TARGET_CATEGORIES]
    # deterministic order: category priority then reference_id
    targets.sort(key=lambda e: (TARGET_CATEGORIES.index(
        e["classification"]), e["reference_id"]))

    docs = [review_entry(e, acquisition_dir) for e in targets]

    # cross-document conflict detection per symbol
    by_symbol = defaultdict(list)
    for d in docs:
        if d["symbol"]:
            by_symbol[d["symbol"]].append(d)
    conflicts = []
    for sym in sorted(by_symbol):
        ds = by_symbol[sym]
        isin_sets = {tuple(d["isin_values_found"]) for d in ds
                     if d["isin_values_found"]}
        if len(isin_sets) > 1:
            conflicts.append({
                "symbol": sym, "kind": "distinct_isin_values_across_docs",
                "isin_values": sorted({v for s in isin_sets for v in s}),
                "reference_ids": sorted(d["reference_id"] for d in ds)})
        date_sets = {frozenset(d["event_date_candidates"]) for d in ds
                     if d["event_date_candidates"]}
        if len(date_sets) > 1:
            conflicts.append({
                "symbol": sym, "kind": "distinct_event_date_sets",
                "date_sets": sorted(
                    sorted(s) for s in date_sets),
                "reference_ids": sorted(d["reference_id"] for d in ds)})

    # unresolved facts: facts still needing primary evidence
    unresolved = []
    for sym in sorted(by_symbol):
        ds = by_symbol[sym]
        cats = {d["target_category"] for d in ds}
        if "listing_commencement" in cats:
            direct_dated = [d for d in ds
                            if d["target_category"] == "listing_commencement"
                            and d["classification"]
                            == "DIRECT_PRIMARY_EVIDENCE"
                            and d["effective_date"]]
            if not direct_dated:
                unresolved.append({
                    "symbol": sym, "fact": "listing_commencement_date",
                    "status": "unresolved",
                    "needed": "NEPSE listing approval / commencement "
                              "circular or official listing record "
                              "stating the effective date"})
        if "isin_identity" in cats:
            direct_isin = [d for d in ds
                           if d["target_category"] == "isin_identity"
                           and d["classification"]
                           == "DIRECT_PRIMARY_EVIDENCE"
                           and d["isin_values_found"]]
            if not direct_isin:
                unresolved.append({
                    "symbol": sym, "fact": "isin_assignment_or_value",
                    "status": "unresolved",
                    "needed": "official ISIN allocation/assignment "
                              "record or security-master entry for "
                              "the symbol"})

    return {
        "review_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "queue_source": str(queue_path),
        "queue_ledger_generated_at": queue.get("ledger_generated_at"),
        "acquisition_dir": str(acquisition_dir),
        "review_stamp": stamp,
        "target_categories": list(TARGET_CATEGORIES),
        "targets_expected": len(targets),
        "documents_reviewed": sum(1 for d in docs
                                  if d["review_status"] == "reviewed"),
        "payloads_hash_verified": sum(
            1 for d in docs if d["payload_hash_verified"]),
        "classification_counts": dict(Counter(
            d["classification"] for d in docs)),
        "confidence_counts": dict(Counter(
            d["confidence"] for d in docs)),
        "documents": docs,
        "cross_document_conflicts": conflicts,
        "unresolved_facts": unresolved,
        "methodology": (
            "Deterministic keyword/regex evidence extraction over full "
            "pypdf page text (max 250 pages); payload SHA-256 and byte "
            "size re-verified before review; dates recorded verbatim "
            "and never calendar-converted; classification rules are "
            "fixed in tools/p164_listing_isin_review.py. Document "
            "review only — no lifecycle, identity or admission "
            "adjudication."),
        "admitted_records": 0,
    }


def write_csv_index(result: dict, path: Path) -> None:
    fields = ["reference_id", "capture_id", "symbol", "target_category",
              "document_sha256", "document_date", "effective_date",
              "document_type", "classification", "confidence",
              "supports_fact", "payload_hash_verified", "pages",
              "review_status"]
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for d in result["documents"]:
            row = {k: d.get(k) for k in fields}
            row["document_type"] = json.dumps(
                d.get("document_type") or {}, sort_keys=True)
            row["supports_fact"] = "|".join(d.get("supports_fact") or [])
            w.writerow(row)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("review")
    rp.add_argument("--queue", required=True)
    rp.add_argument("--acquisition-dir", required=True)
    rp.add_argument("--out-dir", default="evidence")
    rp.add_argument("--stamp", default=None)
    args = ap.parse_args()

    if args.cmd == "review":
        result = run_review(Path(args.queue),
                            Path(args.acquisition_dir), args.stamp)
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        stamp = result["review_stamp"]
        (out / f"p164_listing_isin_review_{stamp}.json").write_text(
            json.dumps(result, indent=1, sort_keys=True) + "\n")
        write_csv_index(result, out / f"p164_listing_isin_evidence_"
                               f"index_{stamp}.csv")
        print(json.dumps({
            "targets_expected": result["targets_expected"],
            "documents_reviewed": result["documents_reviewed"],
            "payloads_hash_verified": result["payloads_hash_verified"],
            "classification_counts": result["classification_counts"],
            "conflicts": len(result["cross_document_conflicts"]),
            "unresolved_facts": len(result["unresolved_facts"]),
        }, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
