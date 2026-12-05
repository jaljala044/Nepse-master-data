#!/usr/bin/env python3
"""Agent-4 CA03: ratio/unit review notes from cross-source comparison.

Documents the GMFIL original-vs-revised proposal resolution path and
the bonusShare/cashDividend unit hypothesis, so downstream agents do
not compute adjustment factors on unverified units.

Evidence:
  - OCR'd CA notices ca-87e15ab6b06be22d (proposal) and
    ca-369bf23eda4829e5 (revised) — UNVERIFIED_OCR_REVIEW
  - NEPSE-app dividend filings app_ids 13656/19790/19936
    (DECLARED_UNATTESTED)

Emits evidence/p_agent4_ratio_review_notes_2026-12-03.json
admitted_records=0.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
OUT = EV / "p_agent4_ratio_review_notes_2026-12-03.json"


def main():
    notes = {
        "artifact": "p_agent4_ratio_review_notes",
        "generated": "2026-12-03", "agent": 4,
        "task": "CA03 ratio verification notes",
        "unit_hypothesis": {
            "cashDividend": "percent (e.g. GMFIL 0.37 ~ '०.३७ प्रतिशत')",
            "bonusShare": "shares-per-old-share (GMFIL 7.0 ~ '७०० "
                          "प्रतिशत' = 7:1 bonus; 6.5 ~ 650%)",
            "rightShare": "unverified — no corroborating OCR text yet",
            "status": "HYPOTHESIS_REQUIRES_NOTICE_PDF_REVIEW",
        },
        "gmfil_case": {
            "symbol": "GMFIL", "fiscal_year": "2078-2079",
            "filings": [
                {"application_id": 19790, "added_date":
                 "2022-12-20T16:30:15.457",
                 "cashDividend": 0.37, "bonusShare": 7.0,
                 "role": "earlier declaration (proposal)"},
                {"application_id": 19936, "added_date":
                 "2022-12-26T16:41:06.887",
                 "cashDividend": 0.34, "bonusShare": 6.5,
                 "role": "later declaration (revised, 'संशोधित')"},
            ],
            "ocr_notices": [
                {"capture_id": "ca-87e15ab6b06be22d",
                 "subject": "बोनस शेयर तथा नगद लाभांश प्रस्ताव बारे",
                 "ocr_terms": "७.०० प्रतिशत BONUS + 0.30 प्रतिशत DIV "
                              "(OCR digits unreliable: '७.००' likely "
                              "७००; amounts रु.६,६४५,२८,००० bonus / "
                              "रु.३४,०१,४७३.९८ dividend)",
                 "paid_up_implied_ratio": "664,528,000 / ~94.9cr "
                                          "paid-up ~= 7.0 -> 700% bonus"},
                {"capture_id": "ca-369bf23eda4829e5",
                 "subject": "संशोधित बोनस शेयर तथा नगद लाभांश बारे",
                 "ocr_terms": "७०० प्रतिशत BONUS (कर प्रयोजन) + "
                              "०.३७ प्रतिशत DIV header; details "
                              "६.५० प्रतिशतले रु.६,१७,७६,००० bonus + "
                              "0.3% रु.३२,५१,३६८.४२ dividend — "
                              "digit-level OCR conflicts unresolved",
                 "paid_up_implied_ratio": "617,760,000 / ~94.9cr "
                                          "~= 6.5 -> 650% bonus"},
            ],
            "assessment": "App filings show two FY2078/79 declarations "
                          "6 days apart: (0.37, 7.0) then (0.34, 6.5). "
                          "Revised notice lowers bonus 700%->650% and "
                          "cash dividend ~0.37->~0.34 (OCR shows both "
                          "0.37 and 0.30/0.3% — digit conflicts need "
                          "page-image review). FINAL terms = the LATER "
                          "filing pending Agent 10 primary-document "
                          "verification.",
            "verification_status": "UNRESOLVED_PENDING_PAGE_REVIEW",
        },
        "semantics": "No adjustment factor may be computed from these "
                     "notes. All values DECLARED_UNATTESTED or "
                     "UNVERIFIED_OCR_REVIEW.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(notes, ensure_ascii=False, indent=1))
    print("wrote", OUT.name)


if __name__ == "__main__":
    main()
