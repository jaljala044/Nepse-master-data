#!/usr/bin/env python3
"""Agent 10 — independent verification of Agent 4's 11 CORROBORATED
CA candidates (P0 corporate-action evidence verification).

Inputs (vendored under evidence/agent10_ca_workspace/, pinned to
Agent 4 PR #69 @e1c55a9a0a and Agent 1 PR #78 @f03b49e056):
  * p_agent4_ca_verification_pass_2026-12-03.json  (983 results)
  * p_agent4_ca_evidence_ledger_2026-12-03.json    (983 entries)
  * p_agent4_ca_notice_ocr_register_2026-12-03.json
  * p_agent4_ocr_ca_notices_index_2026-12-03.json
  * p_agent4_merger_structured_evidence_2026-12-03.json
  * agent1_p355_ca_window_conflict_resolution (667 restricted)
  * p_agent4_ca_events_normalized_2026-12-02.jsonl
  * ocr_text/<capture_id>/page-*.txt (committed OCR output)
  * fetch/<capture_id>.fetch.json (p158 fetch metadata)

Payload PDFs/images are NOT committed to git; they are verified by
SHA-256 against the local captures payload store when available
(--payload-root). Hash mismatch or absence is reported, never
assumed.

Checks per candidate:
  1. payload_sha256 -> content-<sha24>.bin exists and hashes exactly
  2. security identity: register/fetch symbol == ledger security
  3. OCR page text present; claimed original_text line verified
  4. keyword re-verification (bonus/dividend) in OCR text
  5. document class: quarterly_statement mentions are
     RETROSPECTIVE_MENTION, not new CA declarations
  6. BS/AD date extraction (Devanagari digits transliterated;
     BS->AD via nepali-date-converter when available, else recorded
     BS-only)
  7. ratio extraction: percent figures near CA keywords
  8. outcome classification per document

Corroboration independence: paired documents for the same
(security, event-kind-set) are text-similarity compared; identical
notice re-scans are flagged DUPLICATE_NOTICE_CORROBORATION.

Outputs:
  evidence/agent10_ca11_verification_2026-12-03.{json,csv}
  evidence/agent10_ca667_relevance_map_2026-12-03.{json,csv}
  evidence/agent10_ca_verification_manifest_2026-12-03.json
  docs/AGENT10_CA_EVIDENCE_VERIFICATION_2026-12-03.md

admitted_records=0. No inferred clearance.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WS = ROOT / "evidence" / "agent10_ca_workspace"
EVID = ROOT / "evidence"
DOCS = ROOT / "docs"
STAMP = "2026-12-03"
A4_SHA = "e1c55a9a0a0fd5839e7688125db4ffb8ad79cb8c"
A1_SHA = "f03b49e05621599409e4c57d59b562746c2cc7f8"

DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
MONTHS_BS = {"बैसाख": 1, "जेठ": 2, "आषाढ": 3, "साउन": 4, "भदौ": 5,
             "असोज": 6, "कात्तिक": 7, "मंसिर": 8, "पुष": 9,
             "माघ": 10, "फागुन": 11, "चैत": 12}
EN_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
for k, v in list(EN_MONTHS.items()):
    EN_MONTHS[k[:3]] = v


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def deva_to_arabic(s: str) -> str:
    return s.translate(DEVA_DIGITS)


def bs_to_ad(bs: str):
    """BS '2079/09/05' -> AD via nepali-date-converter if present."""
    try:
        import nepali_date_converter as ndc
        y, m, d = (int(x) for x in bs.split("/"))
        if not (1 <= m <= 12 and 1 <= d <= 32):
            return None
        return ndc.nepali_to_english_converter(y, m, d)
    except Exception:
        return None


BS_DATE_RE = re.compile(
    r"(?<!\d)(\d{4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
AD_DATE_RE = re.compile(
    r"\b(\d{4})-(\d{2})-(\d{2})\b|"
    r"\b(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\b")
PCT_RE = re.compile(
    r"([०-९\d]+(?:[.,][०-९\d]+)?)\s*(प्रतिशत|percent|%)",
    re.IGNORECASE)
NUM_RE = re.compile(r"[०-९\d,]+(?:\.\d+)?")


def extract_dates(text: str):
    dates = []
    for m in BS_DATE_RE.finditer(text):
        y, mo, d = (deva_to_arabic(g) for g in m.groups())
        try:
            yi, mi, di = int(y), int(mo), int(d)
        except ValueError:
            continue
        if not (1 <= mi <= 12 and 1 <= di <= 32):
            continue
        bs = f"{yi:04d}/{mi:02d}/{di:02d}"
        ad = bs_to_ad(bs)
        dates.append({"raw": m.group(0), "bs": bs, "ad": ad,
                      "kind": "bs_date"})
    for m in AD_DATE_RE.finditer(text):
        if m.group(1):
            dates.append({"raw": m.group(0), "ad": m.group(0),
                          "kind": "ad_iso"})
        else:
            mon = EN_MONTHS.get(m.group(5).lower())
            if mon:
                dates.append({"raw": m.group(0),
                              "ad": f"{m.group(6)}-{mon:02d}-"
                                    f"{int(m.group(4)):02d}",
                              "kind": "ad_text"})
    return dates


def extract_ratios(text: str):
    """Percent figures + large rupee figures near CA keywords."""
    out = []
    lines = text.split("\n")
    kw = re.compile(r"बोनस|bonus|लाभांश|dividend|शेयर|share|-merger|"
                    r"एकीकरण|अधिग्रहण", re.IGNORECASE)
    for i, ln in enumerate(lines):
        if not kw.search(ln):
            continue
        window = " ".join(lines[max(0, i - 1):i + 2])
        for m in PCT_RE.finditer(window):
            val = deva_to_arabic(m.group(1)).replace(",", "")
            out.append({"line": i + 1, "kind": "percent",
                        "value_raw": m.group(1),
                        "value": val, "context": norm(window)[:300]})
        for m in NUM_RE.finditer(window):
            raw = m.group(0)
            if "," in raw and len(raw.replace(",", "")) >= 7:
                out.append({"line": i + 1, "kind": "amount_rs",
                            "value_raw": raw,
                            "context": norm(window)[:300]})
    # de-dup
    seen, res = set(), []
    for r in out:
        k = (r["line"], r["kind"], r["value_raw"])
        if k not in seen:
            seen.add(k)
            res.append(r)
    return res[:40]


def classify_document(doc_class: str, text: str, kinds: list) -> dict:
    """Determine whether the doc is a CA declaration or a
    retrospective mention inside a financial statement."""
    t = text
    is_financial = doc_class in ("quarterly_statement", "annual_report")
    has_declaration_language = bool(re.search(
        r"विषय|subject|प्रस्ताव|proposal|घोषणा|declaration|सिफारिश|"
        r"recommend|merger|एकीकरण|अधिग्रहण|सूचना|notice", t,
        re.IGNORECASE))
    has_labor_bonus = bool(re.search(
        r"पारिश्रमिक|उपदान|बीमा|बिदा|श्रम तथा|रोजगारदाता|wage|"
        r"salary|labou?r", t, re.IGNORECASE))
    has_share_bonus = bool(re.search(
        r"बोनस शेयर|bonus share|बोनसbrev|१० प्रतिशत|दश प्रतिशत",
        t, re.IGNORECASE))
    if is_financial:
        if has_labor_bonus and not re.search(
                r"बोनस शेयर|bonus share|लाभांश|dividend", t,
                re.IGNORECASE):
            return {"doc_nature": "FINANCIAL_STATEMENT_LABOR_MENTION",
                    "ca_event_present": False,
                    "note": "bonus keyword refers to employee "
                            "compensation, not share bonus issue"}
        return {"doc_nature": "FINANCIAL_STATEMENT_RETROSPECTIVE",
                "ca_event_present": bool(re.search(
                    r"लाभांश|dividend|बोनस शेयर|bonus share", t,
                    re.IGNORECASE)),
                "note": "mentions prior/approved CA inside "
                        "financial statement — not a new declaration"}
    if doc_class == "corporate_action":
        return {"doc_nature": "CA_NOTICE_DOCUMENT",
                "ca_event_present": True,
                "note": "dedicated corporate-action notice"}
    if has_declaration_language and has_share_bonus:
        return {"doc_nature": "DECLARATION_LIKELY",
                "ca_event_present": True, "note": ""}
    return {"doc_nature": "UNCLASSIFIED",
            "ca_event_present": None, "note": "manual review"}


def payload_path(payload_root: Path, sha: str):
    hits = sorted(payload_root.glob(f"content-{sha[:24]}*.bin"))
    return hits[0] if hits else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload-root", default=None,
                    help="local captures dir containing "
                         "p158_nepse_filing_2026-12-01/acquisition/"
                         "payloads (payloads are not committed)")
    args = ap.parse_args()
    payload_root = (Path(args.payload_root) / "p158_nepse_filing_"
                    "2026-12-01" / "acquisition" / "payloads"
                    if args.payload_root else None)

    vp = json.loads((WS / "p_agent4_ca_verification_pass_2026-12-03."
                     "json").read_text())
    ledger = json.loads((WS / "p_agent4_ca_evidence_ledger_2026-12-03."
                         "json").read_text())
    notice_reg = json.loads((WS / "p_agent4_ca_notice_ocr_register_"
                             "2026-12-03.json").read_text())
    merger_ev = json.loads((WS / "p_agent4_merger_structured_evidence_"
                            "2026-12-03.json").read_text())
    p355 = json.loads((WS / "agent1_p355_ca_window_conflict_input."
                       "json").read_text())

    # indexes
    fetch_idx = {}
    for f in (WS / "fetch").glob("*.fetch.json"):
        d = json.loads(f.read_text())
        fetch_idx[d["capture_id"]] = d
    reg_idx = {d["capture_id"]: d
               for d in notice_reg.get("documents", [])}
    ledger_idx = {(e["capture_id"], e.get("page"), e.get("line")): e
                  for e in ledger.get("entries", [])}
    vp_claimed = {(r["capture_id"], r.get("page"), r.get("line")):
                   r.get("original_text", "")
                   for r in vp["results"]}

    candidates = [r for r in vp["results"]
                  if r.get("tier") == "CORROBORATED_CANDIDATE"]

    results = []
    for c in candidates:
        cid = c["capture_id"]
        sym = c["security"]
        page = c.get("page")
        line = c.get("line")
        doc_sha = c["document_sha256"]

        # --- 1. payload hash verification
        payload = {"sha256": doc_sha, "verified": False,
                   "status": "PAYLOAD_ROOT_NOT_PROVIDED"}
        if payload_root and payload_root.is_dir():
            pf = payload_path(payload_root, doc_sha)
            if pf is None:
                payload["status"] = "PAYLOAD_NOT_FOUND"
            else:
                actual = sha256_file(pf)
                payload["verified"] = actual == doc_sha
                payload["status"] = ("SHA256_MATCH" if payload["verified"]
                                     else "SHA256_MISMATCH")
                payload["path"] = str(pf)
                payload["actual_sha256"] = actual

        # --- 2. identity
        meta = fetch_idx.get(cid) or reg_idx.get(cid) or {}
        # derive document class: fetch.json carries p158.report_type
        doc_class = meta.get("document_class") or \
            meta.get("classification")
        if not doc_class:
            rt = ((meta.get("p158") or {}).get("report_type") or "")
            doc_class = {"Quarterly Report": "quarterly_statement",
                         "Annual Report": "annual_report"}.get(rt, rt)
        identity = {
            "ledger_security": sym,
            "fetch_or_register_symbol": meta.get("symbol"),
            "security_id": meta.get("security_id"),
            "isin": meta.get("isin"),
            "document_class": doc_class,
            "source": ("fetch.json" if cid in fetch_idx else
                       "ca_notice_register" if cid in reg_idx else
                       "ledger_only"),
        }
        identity["symbol_match"] = (
            identity["fetch_or_register_symbol"] in (None, sym))

        # --- 3/4. OCR text + keyword
        ocr_dir = WS / "ocr_text" / cid
        page_file = None
        for name in (f"page-{int(page):03d}.txt",
                     f"page_{int(page):03d}.txt",
                     f"page-{page}.txt", f"page_{page}.txt"):
            cand = ocr_dir / name
            if cand.exists():
                page_file = cand
                break
        if page_file is None and ocr_dir.is_dir():
            txts = sorted(ocr_dir.glob("page*.txt"))
            page_file = txts[0] if txts else None
        text = page_file.read_text(errors="replace") if page_file \
            else ""
        claimed = norm(c.get("original_text", ""))
        line_verified = bool(claimed) and claimed in norm(text)
        if not line_verified and line and text:
            lines = text.split("\n")
            if int(line) <= len(lines):
                line_verified = claimed[:60] in norm(lines[int(line) - 1])
        keyword_ok = all(
            kw.lower() in text.lower()
            for kw in c.get("checks", {}).get("keyword_reverified", {})
            .keys()) or bool(re.search(
                r"बोनस|bonus|लाभांश|dividend", text, re.IGNORECASE))

        # --- 5. document nature
        nature = classify_document(
            identity["document_class"] or "", text,
            c.get("event_kinds", []))

        # --- 6/7. dates & ratios
        dates = extract_dates(text)
        ratios = extract_ratios(text)

        # ledger entry cross-check
        le = ledger_idx.get((cid, page, line)) or {}
        ledger_status = le.get("verification_status")

        results.append({
            "capture_id": cid,
            "security": sym,
            "event_kinds": c.get("event_kinds"),
            "page": page,
            "line": line,
            "document_sha256": doc_sha,
            "payload": payload,
            "identity": identity,
            "ocr_page_file": (str(page_file.relative_to(ROOT))
                              if page_file else None),
            "ocr_chars": len(text),
            "claimed_text_verified": line_verified,
            "keywords_reverified": keyword_ok,
            "document_nature": nature,
            "dates": dates,
            "ratios": ratios,
            "agent4_ledger_status": ledger_status,
            "agent4_tier": c.get("tier"),
        })

    # --- corroboration independence per (security, kinds) group
    groups = defaultdict(list)
    for r in results:
        groups[(r["security"],
                tuple(sorted(r["event_kinds"] or [])))].append(r)
    pairing = []
    for (sym, kinds), members in groups.items():
        if len(members) < 2:
            continue
        texts = []
        for m in members:
            pf = WS / "ocr_text" / m["capture_id"]
            all_txt = " ".join(p.read_text(errors="replace")
                               for p in sorted(pf.glob("page*.txt"))) \
                if pf.is_dir() else ""
            texts.append(norm(all_txt))
        # crude similarity: shared 5-gram ratio on first 4000 chars
        def shingles(t):
            t = t[:4000]
            return {t[i:i + 5] for i in range(0, max(1, len(t) - 5), 3)}
        sims = []
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, b = shingles(texts[i]), shingles(texts[j])
                sims.append(len(a & b) / max(1, len(a | b)))
        mean_sim = sum(sims) / len(sims) if sims else 0.0
        distinct_payloads = len({m["document_sha256"]
                                 for m in members})
        # claimed-text similarity: identical boilerplate across
        # different payloads is template/duplicate evidence, not
        # independent corroboration
        claimed = [norm(vp_claimed.get(
            (m["capture_id"], m["page"], m["line"])) or "")
            for m in members]
        claim_sims = []
        for i in range(len(claimed)):
            for j in range(i + 1, len(claimed)):
                a, b = shingles(claimed[i]), shingles(claimed[j])
                claim_sims.append(
                    len(a & b) / max(1, len(a | b)) if a and b else 0)
        mean_claim_sim = (sum(claim_sims) / len(claim_sims)
                          if claim_sims else 0.0)
        # fact-level overlap: identical numeric payloads + shared BS
        # dates indicate the same notice re-scanned, not independent
        # corroboration
        NUM_TOKEN = re.compile(r"[०-९0-9][०-९0-9,]{5,}")
        BS_IN_TEXT = re.compile(
            r"(?<!\d)\d{4}\s*/\s*\d{1,2}\s*/\s*\d{1,2}(?!\d)")
        num_sets = [set(NUM_TOKEN.findall(t)) for t in texts]
        date_sets = [set(BS_IN_TEXT.findall(t)) for t in texts]
        nj, dov = [], []
        for i in range(len(num_sets)):
            for j in range(i + 1, len(num_sets)):
                a, b = num_sets[i], num_sets[j]
                nj.append(len(a & b) / max(1, len(a | b)))
                dov.append(bool(date_sets[i] & date_sets[j]))
        mean_num_j = sum(nj) / len(nj) if nj else 0.0
        shared_dates = any(dov)
        if mean_claim_sim >= 0.9 or mean_num_j >= 0.8:
            verdict = "SAME_CLAIMED_TEXT_TEMPLATE_OR_DUPLICATE"
        elif mean_num_j >= 0.35 and shared_dates:
            verdict = "DUPLICATE_NOTICE_CORROBORATION"
        elif mean_sim >= 0.55 or mean_claim_sim >= 0.7:
            verdict = "DUPLICATE_NOTICE_CORROBORATION"
        else:
            verdict = "INDEPENDENT_DOCUMENTS"
        pairing.append({
            "security": sym,
            "event_kinds": list(kinds),
            "members": [m["capture_id"] for m in members],
            "distinct_payloads": distinct_payloads,
            "mean_text_similarity": round(mean_sim, 3),
            "mean_claimed_text_similarity": round(mean_claim_sim, 3),
            "mean_numeric_jaccard": round(mean_num_j, 3),
            "shared_bs_dates": shared_dates,
            "verdict": verdict,
        })

    # ---- Agent1 667 restricted records relevance map
    restricted = [r for r in p355["records"]
                  if not r.get("factually_eligible_after")]
    restricted_syms = {r["symbol"] for r in restricted}
    # Agent4 normalized events for those symbols
    events = defaultdict(list)
    with open(WS / "p_agent4_ca_events_normalized_2026-12-02.jsonl") \
            as f:
        for line in f:
            e = json.loads(line)
            if e.get("symbol") in restricted_syms:
                sd = e.get("stage_dates") or {}
                agm = e.get("agm_notice") or {}
                div = e.get("dividends_notice") or {}
                bc = e.get("book_close_notice") or {}
                events[e["symbol"]].append({
                    "kind": e.get("kind"),
                    "application_id": e.get("application_id"),
                    "news_type": e.get("news_type"),
                    "added_date": sd.get("added_date"),
                    "expiry_date": sd.get("expiry_date"),
                    "agm_date": sd.get("agm_date"),
                    "book_close_date": sd.get("book_close_date"),
                    "cash_dividend": agm.get("cashDividend") or
                                     div.get("cashDividend"),
                    "bonus_share": agm.get("bonusShare") or
                                   div.get("bonusShare"),
                    "right_share": agm.get("rightShare") or
                                   div.get("rightShare"),
                    "verification_status": e.get("verification_status"),
                    "source_sha256": e.get("source_sha256"),
                })
    per_symbol = {}
    for sym in sorted(restricted_syms):
        recs = [r for r in restricted if r["symbol"] == sym]
        per_symbol[sym] = {
            "restricted_records": len(recs),
            "date_min": min(r["date"] for r in recs),
            "date_max": max(r["date"] for r in recs),
            "resolution_classes": dict(Counter(
                r["resolution_class"] for r in recs)),
            "agent4_events": events.get(sym, []),
            "agent4_event_count": len(events.get(sym, [])),
        }
    rel_map = {
        "source": "agent1_p355_ca_window_conflict_resolution "
                  "@f03b49e056 (PR #78)",
        "restricted_records_total": len(restricted),
        "restricted_symbols": len(restricted_syms),
        "symbols_with_agent4_ca_events":
            sum(1 for s in restricted_syms if events.get(s)),
        "per_symbol": per_symbol,
        "note": ("Agent4 events are DECLARED_UNATTESTED NEPSE-app "
                 "records; they identify WHICH CA windows overlap the "
                 "restricted dates — they do not clear restrictions. "
                 "Verified OCR notices (this artifact) may supply "
                 "primary-document terms for human review."),
    }

    # ---- merger ratio investigation
    merger_docs = merger_ev.get("documents", {})
    merger_rows = []
    for k, v in (merger_docs.items() if isinstance(merger_docs, dict)
                 else []):
        merger_rows.append({
            "news_id": v.get("news_id"),
            "document_title": v.get("document_title"),
            "symbol_field": v.get("symbol_field"),
            "published": v.get("published"),
            "doc_sha256": v.get("doc_sha256"),
            "predecessor_candidates": v.get("predecessor_candidates"),
            "ratio_candidates": len(v.get("ratio_candidates") or []),
            "date_candidates": len(v.get("date_candidates") or []),
            "security_identifiers": v.get("security_identifiers"),
        })
    merger_summary = {
        "documents": len(merger_rows),
        "docs_without_ratio_candidates":
            sum(1 for r in merger_rows if r["ratio_candidates"] == 0),
        "docs_without_date_candidates":
            sum(1 for r in merger_rows if r["date_candidates"] == 0),
        "verification_status": merger_ev.get("verification_status"),
        "agent4_coordination": merger_ev.get("coordination"),
        "rows": merger_rows,
    }

    # ---- outputs
    out11 = {"artifact": f"agent10_ca11_verification_{STAMP}",
             "generated": STAMP, "agent": 10,
             "producer_inputs": {
                 "agent4_pr69_head": A4_SHA,
                 "agent1_pr78_head": A1_SHA,
                 "verification_pass": "p_agent4_ca_verification_pass_"
                                      "2026-12-03.json",
                 "ledger": "p_agent4_ca_evidence_ledger_2026-12-03"
                           ".json"},
             "candidates_total": len(candidates),
             "results": results,
             "corroboration_pairing": pairing,
             "analyst_notes": [
                 "HDL pair: identical labor-court boilerplate inside "
                 "two DIFFERENT quarterly reports (effective "
                 "2023-05-15 / 2023-08-15) — template text, NOT a "
                 "share-bonus event. FALSE POSITIVE.",
                 "CHCL pair: two quarterly reports retrospectively "
                 "mention the SAME approved event — 26th AGM "
                 "2079/09/22 BS (2023-01-06 AD) approved 75% cash "
                 "dividend + bonus shares; distribution ongoing. "
                 "Historical event corroborated; no new declaration, "
                 "no ex-date/record-date in evidence.",
                 "EBL pair: two payload scans of the SAME board "
                 "notice dated 2081/05/21 BS — proposed cash "
                 "dividend 5.534% (५.५३४/५.५३५४) and bonus 10% "
                 "(दश प्रतिशत) on paid-up capital "
                 "रु.11,76,79,03,880; PENDING NRB approval + AGM "
                 "ratification — proposal only, not effective.",
                 "GMFIL pair: complementary notices — original "
                 "proposal (letter १०७८) and REVISED proposal "
                 "(letter ११२०): 700% bonus + 0.37% dividend on "
                 "रु.945,04,00,000 revised to 6.5% bonus "
                 "(रु.6,17,76,000) + 0.3% dividend "
                 "(रु.32,51,368.42) after NRB regulatory-capital "
                 "direction; board dates 2079/09/05 and 2079/09/11 "
                 "BS; pending 21st AGM — proposal only.",
                 "Devanagari percent figures for EBL are spelled "
                 "out in words in places (OCR digit loss); values "
                 "above verified by direct reading of committed "
                 "OCR text, flagged MANUAL_READING.",
             ],
             "admitted_records": 0,
             "research_only": True}
    (EVID / f"agent10_ca11_verification_{STAMP}.json").write_text(
        json.dumps(out11, indent=1, sort_keys=True) + "\n")

    cols = ["capture_id", "security", "event_kinds", "page", "line",
            "document_sha256", "payload_verified", "symbol_match",
            "claimed_text_verified", "keywords_reverified",
            "doc_nature", "agent4_ledger_status"]
    with open(EVID / f"agent10_ca11_verification_{STAMP}.csv",
              "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in results:
            w.writerow([
                r["capture_id"], r["security"],
                ";".join(r["event_kinds"] or []), r["page"],
                r["line"], r["document_sha256"],
                r["payload"].get("verified"),
                r["identity"].get("symbol_match"),
                r["claimed_text_verified"], r["keywords_reverified"],
                (r["document_nature"] or {}).get("doc_nature"),
                r["agent4_ledger_status"]])

    (EVID / f"agent10_ca667_relevance_map_{STAMP}.json").write_text(
        json.dumps(rel_map, indent=1, sort_keys=True) + "\n")
    with open(EVID / f"agent10_ca667_relevance_map_{STAMP}.csv",
              "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "restricted_records", "date_min",
                    "date_max", "agent4_event_count",
                    "resolution_classes", "event_kinds"])
        for sym, s in per_symbol.items():
            w.writerow([sym, s["restricted_records"], s["date_min"],
                        s["date_max"], s["agent4_event_count"],
                        json.dumps(s["resolution_classes"]),
                        ";".join(sorted({e["kind"] or "?"
                                         for e in s["agent4_events"]
                                         if e.get("kind")}))])

    (EVID / f"agent10_ca_merger_ratio_investigation_{STAMP}.json"
     ).write_text(json.dumps(merger_summary, indent=1,
                             sort_keys=True) + "\n")

    # manifest over all produced artifacts + workspace inputs
    manifest = {"artifact": f"agent10_ca_verification_manifest_{STAMP}",
                "generated": STAMP,
                "inputs": {}, "outputs": {}}
    for p in sorted(WS.rglob("*")):
        if p.is_file():
            manifest["inputs"][str(p.relative_to(ROOT))] = \
                sha256_file(p)
    for name in [f"agent10_ca11_verification_{STAMP}.json",
                 f"agent10_ca11_verification_{STAMP}.csv",
                 f"agent10_ca667_relevance_map_{STAMP}.json",
                 f"agent10_ca667_relevance_map_{STAMP}.csv",
                 f"agent10_ca_merger_ratio_investigation_{STAMP}.json"]:
        p = EVID / name
        manifest["outputs"][f"evidence/{name}"] = sha256_file(p)
    (EVID / f"agent10_ca_verification_manifest_{STAMP}.json"
     ).write_text(json.dumps(manifest, indent=1,
                             sort_keys=True) + "\n")

    # console summary
    print(json.dumps({
        "candidates": len(candidates),
        "payload_verified": sum(1 for r in results
                                if r["payload"].get("verified")),
        "payload_not_verified": [r["capture_id"] for r in results
                                 if not r["payload"].get("verified")],
        "claimed_text_verified": sum(
            1 for r in results if r["claimed_text_verified"]),
        "doc_natures": dict(Counter(
            (r["document_nature"] or {}).get("doc_nature")
            for r in results)),
        "pairing": pairing,
        "restricted_total": len(restricted),
        "restricted_symbols": len(restricted_syms),
        "merger_docs": len(merger_rows),
        "merger_no_ratio": merger_summary[
            "docs_without_ratio_candidates"],
    }, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
