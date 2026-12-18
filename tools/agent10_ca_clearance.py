#!/usr/bin/env python3
"""Agent 10 — final CA factual clearance for the 667 restricted
records (event-level adjudication).

Consumes Agent 4 @c27f02ab: p355 triggering events, app-CA docs
index + OCR register + app-CA OCR index, unit verification
(203 filings / 50 symbols, direct-percent AND x100 hypotheses),
case verification notes (NIMB / KLBSL / GMFIL).

Per triggering event it verifies, where evidence exists:

  * payload integrity (notice file sha256 vs docs index)
  * OCR completion status (Agent 4's app-CA OCR corpus)
  * unit-correct amount corroboration — declared
    cashDividend/bonusShare/rightShare tested as direct percent AND
    x100 (shares-per-share) against OCR'd percentages, using BOTH
    Agent 4's unit_verification verdicts and Agent 10's own
    extraction (generic percent scan of OCR text)
  * security identity (event symbol vs OCR-register symbol)
  * fiscal period plausibility (fy vs added_date)
  * book-close / effective-date mentions in notice text
  * approval status — app filings are DECLARED_UNATTESTED; notice
    text may evidence board/AGM approval language but never
    constitutes attestation

Output: per-event decisions + per-record rollup. Nothing clears a
restriction: VERIFIED_DISTRIBUTION_EVENT means the *event facts*
are corroborated by a hash-bound notice image; restrictions still
require Agent 1/owner adjudication.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT / "tools"))
import agent10_ca_final_adjudication as adj  # noqa: E402
import agent10_ca_primary_recovery as rec  # noqa: E402

WS = ROOT / "evidence" / "agent10_ca_workspace"
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
ADMITTED = 0


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _in_pcts(val, pcts):
    try:
        v = round(float(val), 2)
    except (TypeError, ValueError):
        return False
    return any(abs(round(float(p["value"]), 2) - v) <= 0.011
               for p in pcts)


APPROVAL_RE = re.compile(
    r"वार्षिक\s*साधारण\s*सभा|साधारण\s*सभा|"
    r"वार्षिक\s*बैठक|\bAGM\b|annual\s+general\s+meeting|"
    r"साधारण\s*बैठक|बोर्ड\s*बैठक|approved\s+by",
    re.I)


def approval_language(pages: dict) -> list:
    """Sample lines evidencing AGM/board approval language. Presence
    does NOT constitute attestation — filings stay
    DECLARED_UNATTESTED regardless."""
    hits = []
    for pno in sorted(pages):
        for line in pages[pno].splitlines():
            if APPROVAL_RE.search(line):
                hits.append({"page": pno,
                             "raw": line.strip()[:120]})
                if len(hits) >= 5:
                    return hits
    return hits


def unit_status(unit_checks: dict, amounts: dict, pcts=None):
    """Event-specific unit verification: Agent 4's unit_verification
    flags take precedence; where absent, Agent 10 tests the same
    hypotheses directly against OCR'd percentages — cashDividend/
    rightShare as direct percent, bonusShare as direct percent AND
    x100 (shares-per-share)."""
    pcts = pcts or []
    res = {}
    uc = unit_checks or {}
    cash = amounts.get("dividends_notice.cashDividend")
    bonus = amounts.get("dividends_notice.bonusShare")
    right = amounts.get("dividends_notice.rightShare")
    if cash:
        m = uc.get("div_direct_pct_match")
        if m is None:
            m = _in_pcts(cash, pcts)
        res["cashDividend"] = {
            "value": cash,
            "direct_pct_match": m,
            "unit": "percent" if m else "unverified"}
    if bonus:
        d = uc.get("bonus_direct_pct_match")
        x = uc.get("bonus_x100_pct_match")
        if d is None:
            d = _in_pcts(bonus, pcts)
        if x is None and pcts:
            try:
                x = _in_pcts(float(bonus) * 100, pcts)
            except (TypeError, ValueError):
                x = False
        if d:
            unit = "percent"
        elif x:
            unit = "x100_shares_per_share"
        else:
            unit = "unverified"
        res["bonusShare"] = {"value": bonus, "unit": unit,
                             "direct_pct_match": d,
                             "x100_match": x}
    if right:
        m = _in_pcts(right, pcts) if pcts else False
        res["rightShare"] = {"value": right,
                             "unit": "percent" if m else "unverified",
                             "direct_pct_match": m}
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--appca-pdf-root", required=True)
    ap.add_argument("--appca-ocr-root", required=True)
    args = ap.parse_args()

    trig = json.loads((WS / "p_agent4_p355_triggering_events"
                       "_2026-12-03.json").read_text())
    docs_idx = json.loads((WS / "p_agent4_app_ca_docs_index"
                           "_2026-12-03.json").read_text())
    ocr_reg = json.loads((WS / "p_agent4_app_ca_ocr_register"
                          "_2026-12-03.json").read_text())
    unit_v = json.loads((WS / "p_agent4_unit_verification"
                         "_2026-12-03.json").read_text())
    case_notes = json.loads((WS / "p_agent4_case_verification_notes"
                             "_2026-12-03.json").read_text())

    fp_map = {}
    for r in docs_idx["records"]:
        fp = r["filePath"]
        if r.get("sha256") or fp not in fp_map:
            fp_map[fp] = r
    sha_to_cap = {d["sha256"]: d["capture_id"]
                  for d in ocr_reg["documents"]}
    sha_to_sym = {d["sha256"]: (d.get("symbol")
                               or (d.get("symbols") or [None])[0])
                  for d in ocr_reg["documents"]}
    # unit verification keyed by application_id
    unit_by_app = {}
    for u in unit_v.get("results", []):
        unit_by_app[u.get("application_id")] = u

    pdf_root = Path(args.appca_pdf_root)
    ocr_root = Path(args.appca_ocr_root)
    doc_cache = {}

    def doc_state(sha, fname):
        key = sha + "|" + fname
        if key in doc_cache:
            return doc_cache[key]
        cap = sha_to_cap.get(sha)
        pdf = pdf_root / (fname or f"{sha[:16]}.pdf")
        pdf_ok = pdf.exists() and sha256_file(pdf) == sha
        ocr_dir = ocr_root / (cap or f"appca-{sha[:16]}")
        pages = {}
        if ocr_dir.is_dir():
            for tf in sorted(ocr_dir.glob("page-*.txt")):
                pno = int(re.search(r"(\d+)", tf.name).group(1))
                pages[pno] = tf.read_text(encoding="utf-8",
                                          errors="replace")
        st = ("PDF_VERIFIED_OCR_DONE" if pdf_ok and pages else
              "PDF_VERIFIED_OCR_PENDING" if pdf_ok else
              "PDF_MISSING_OR_HASH_MISMATCH")
        doc_cache[key] = {"status": st, "pages": pages,
                          "capture_id": cap}
        return doc_cache[key]

    event_rows = []
    rec_rows = []
    tier_counts = Counter()
    field_unit_counts = Counter()

    for r in trig["records"]:
        best_tier = "DECLARED_ONLY"
        ev_out = []
        for ev in r.get("triggering_events", []):
            amounts = ev.get("amounts") or {}
            nonzero = {k: v for k, v in amounts.items()
                       if isinstance(v, (int, float)) and v}
            app_id = ev.get("application_id")
            uv = unit_by_app.get(app_id)
            uc = (uv or {}).get("unit_checks") or {}

            docs_state = []
            pdf_ok_any = ocr_done_any = False
            identity_mismatch = []
            facts_all = {"dates": [], "percents": [],
                         "book_close_mentioned": False,
                         "effective_mentioned": False,
                         "approval_language": []}
            for doc in ev.get("documents", []):
                fp = doc.get("filePath")
                ridx = fp_map.get(fp)
                sha = (ridx or {}).get("sha256")
                fname = (ridx or {}).get("file") or ""
                if not sha:
                    docs_state.append({"filePath": fp,
                                       "status": "NO_PAYLOAD"})
                    continue
                st = doc_state(sha, fname)
                reg_sym = sha_to_sym.get(sha)
                if reg_sym and r["symbol"] and reg_sym != \
                        r["symbol"]:
                    identity_mismatch.append(
                        {"sha": sha[:16], "event_symbol":
                         r["symbol"], "doc_symbol": reg_sym})
                entry = {"filePath": fp, "sha256": sha,
                         "status": st["status"],
                         "doc_symbol": reg_sym}
                if st["status"] == "PDF_VERIFIED_OCR_DONE":
                    pdf_ok_any = ocr_done_any = True
                    f = adj.extract_doc_facts(st["pages"])
                    facts_all["dates"] += f["dates"]
                    facts_all["percents"] += f["percents"]
                    facts_all["book_close_mentioned"] |= \
                        f["book_close_mentioned"]
                    facts_all["effective_mentioned"] |= \
                        f["effective_mentioned"]
                    if len(facts_all["approval_language"]) < 5:
                        facts_all["approval_language"] += \
                            approval_language(st["pages"])
                elif st["status"] == "PDF_VERIFIED_OCR_PENDING":
                    pdf_ok_any = True
                docs_state.append(entry)

            # event-specific unit verification against OCR'd
            # percentages (Agent 4 flags preferred, own extraction
            # as fallback for filings outside the 203-filing set)
            units = unit_status(uc, amounts,
                                facts_all["percents"])
            for f, u in units.items():
                field_unit_counts[f"{f}:{u['unit']}"] += 1

            # generic corroboration as cross-check of unit verdicts
            gen = adj.amounts_corroborate(facts_all, amounts) \
                if facts_all["percents"] else "NO_OCR_TEXT"

            # fiscal period sanity: fy '2082-2083' vs added 2026
            fy = ev.get("fiscal_year") or ""
            fy_ok = True
            m = re.match(r"(\d{4})", fy)
            if m:
                fy_ok = int(m.group(1)) in (2079, 2080, 2081, 2082,
                                            2083)

            # event decision
            verified_fields = [f for f, u in units.items()
                               if u["unit"] in (
                                   "percent", "x100_shares_per_share")]
            unverified_fields = [f for f, u in units.items()
                                 if u["unit"] == "unverified"]
            if not nonzero:
                tier = "ZERO_DISTRIBUTION_EVENT"
            elif pdf_ok_any and ocr_done_any and nonzero and \
                    not unverified_fields and verified_fields:
                tier = "VERIFIED_DISTRIBUTION_EVENT"
            elif pdf_ok_any and ocr_done_any:
                tier = "PARTIALLY_CORROBORATED_EVENT"
            elif pdf_ok_any:
                tier = "PENDING_OCR_EVENT"
            else:
                tier = "NO_PAYLOAD_EVENT"
            tier_counts[tier] += 1

            ev_out.append({
                "application_id": app_id,
                "kind": ev.get("kind"),
                "fiscal_year": fy,
                "fy_plausible": fy_ok,
                "added_date": ev.get("stage_dates", {})
                .get("added_date") or ev.get("added_date"),
                "amounts": json.dumps(amounts, ensure_ascii=False),
                "unit_verification": json.dumps(units,
                                                ensure_ascii=False),
                "generic_corroboration": gen,
                "n_dates_extracted": len(facts_all["dates"]),
                "book_close_mentioned":
                    facts_all["book_close_mentioned"],
                "effective_mentioned":
                    facts_all["effective_mentioned"],
                "approval_language": json.dumps(
                    facts_all["approval_language"],
                    ensure_ascii=False),
                "identity_mismatches": json.dumps(
                    identity_mismatch, ensure_ascii=False),
                "documents": json.dumps(docs_state,
                                        ensure_ascii=False),
                "approval_status": "DECLARED_UNATTESTED",
                "decision": tier,
            })
            rank = {"VERIFIED_DISTRIBUTION_EVENT": 5,
                    "PARTIALLY_CORROBORATED_EVENT": 4,
                    "ZERO_DISTRIBUTION_EVENT": 3,
                    "PENDING_OCR_EVENT": 2,
                    "NO_PAYLOAD_EVENT": 1,
                    "DECLARED_ONLY": 0}
            if rank.get(tier, 0) > rank.get(best_tier, 0):
                best_tier = tier
        rec_rows.append({
            "date": r["date"], "symbol": r["symbol"],
            "security_id": r["security_id"],
            "p355_class": r.get("p355_resolution_class"),
            "match_class": r.get("match_class"),
            "n_events": len(ev_out),
            "record_decision": best_tier,
            "events": json.dumps(ev_out, ensure_ascii=False),
            "admitted_records": ADMITTED,
        })

    rec_tiers = Counter(x["record_decision"] for x in rec_rows)

    report = {
        "artifact": "agent10_ca_factual_clearance",
        "generated": STAMP, "agent": 10,
        "task": "event-level factual clearance for 667 records",
        "upstream": {"agent4_head": "c27f02ab",
                     "unit_verification": "203 filings/50 symbols"},
        "event_tiers": dict(tier_counts),
        "record_tiers": dict(rec_tiers),
        "field_unit_counts": dict(field_unit_counts),
        "case_notes": case_notes.get("cases", {}),
        "records": rec_rows,
        "semantics": "VERIFIED_DISTRIBUTION_EVENT = distribution "
                     "facts corroborated by hash-bound notice + "
                     "unit-correct amounts; does NOT clear the "
                     "record restriction (needs Agent1/owner).",
        "verification_status": "UNVERIFIED_OCR_REVIEW",
        "admitted_records": ADMITTED,
    }
    (EVID / f"agent10_ca_clearance_{STAMP}.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False))
    with open(EVID / f"agent10_ca_clearance_{STAMP}.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "date", "symbol", "security_id", "p355_class",
            "match_class", "n_events", "record_decision",
            "admitted_records"])
        w.writeheader()
        for x in rec_rows:
            w.writerow({k: x[k] for k in w.fieldnames})
    print(json.dumps({"event_tiers": dict(tier_counts),
                      "record_tiers": dict(rec_tiers),
                      "field_units": dict(field_unit_counts)},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
