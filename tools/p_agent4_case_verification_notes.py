#!/usr/bin/env python3
"""Agent-4: targeted case verification notes for priority merger/CA
cases — NIMB (NIBL+Mega), KLBSL (Kisan+Jalpa Laghubitta, docs
64670/66007), GMFIL ratio conflict.

Each case records fields extracted from committed OCR page text with
page/line refs, BS->AD conversions, and explicit UNRESOLVED items.
Nothing here is certification — page-image review still required for
digit-level OCR conflicts.

Emits evidence/p_agent4_case_verification_notes_2026-12-03.json
admitted_records=0.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "p_agent4_case_verification_notes_2026-12-03.json"

CASES = {
    "NIMB_NIBL_MEGA_MERGER": {
        "successor_symbol_field": "NIMB",
        "predecessors": ["NIB (NIBL)", "MEGA (Mega Bank Nepal)"],
        "evidence": [
            {"doc": "56523", "page": 2, "line": 31,
             "field": "share_swap_ratio",
             "value": "1:0.10",
             "raw": "नेपाल इन्भेष्टमेन्ट बैंक लिमिटेड र मेगा बैंक नेपाल "
                    "लिमिटेडको कायम हुने शेयर स्वाप अनुपात १:०.१० अनुसार",
             "note": "direction/order per NRB letter listing; NIBL "
                     "listed first — likely NIBL:MEGA=1:0.10 but "
                     "per-entity direction needs page-image review"},
            {"doc": "56523", "kind": "regulatory_approval",
             "note": "NRB final approval under Bank & FIs Act 2073 "
                     "s.73 + merger regulation"},
            {"doc": "56538", "kind": "regulatory_approval",
             "field": "approval_letter_date",
             "bs": "2079-09-19", "ad": "2023-01-03",
             "raw": "पत्र संख्या :- नि.वि. २०७९)८० मिति :- २०७९।०९।१९"},
            {"doc": "58574", "kind": "integrated_operation",
             "field": "integrated_ops_start",
             "bs": "2079-09-27", "ad": "2023-01-11",
             "raw": "नेपाल इन्भेष्टमेण्ट मेगा बैंक लि.को नामबाट मिति "
                    "२०७९/०९/२७ गते देखि एकीकृत कारोबार थालनी"},
            {"doc": "57555", "kind": "regulatory_approval",
             "field": "acquirer_direction",
             "value": "NIBL (company no.5) merges Mega Bank Nepal "
                      "(company no.1229) — NIBL is गाभ्ने/acquirer, "
                      "Mega is गाभिने/merged entity",
             "page": 3,
             "raw": "नेपाल ईन्भेष्टमेन्ट बैंक लि.नं. ५ मा मेगा बैंक "
                    "लि.नं. १२२९ लाई गाभ्ने निर्णय गरेकोमा"},
            {"doc": "58574", "kind": "data_migration_window",
             "bs": "2079-09-24..2079-09-26",
             "ad": "2023-01-08..2023-01-10"},
            {"doc": "58574", "field": "company_registrar_letter",
             "bs": "2079-09-21", "ad": "2023-01-05"},
        ],
        "unresolved": [
            "trading suspension/resumption dates: no notice held "
            "(NEPSE circulars not in corpus) — intervals UNKNOWN",
            "swap-ratio DIRECTION within १:०.१० unresolved: acquirer "
            "=NIBL verified, but whether 1 NIBL↔0.10 Mega or "
            "1 Mega→0.10 NIMB requires the merger scheme document "
            "(not held) — do NOT use for adjustment factors",
            "ISINs of predecessor securities not extracted",
        ],
        "relevance": "MEGA is one of the BLOCKED_EXTERNAL dispute "
                     "symbols — this chain is partial lifecycle "
                     "evidence for Agent 1/3.",
    },
    "KLBSL_JALPA_MERGER": {
        "symbol_field": "MATRI (mismatch — doc concerns KLBSL)",
        "predecessors": ["KLBSL (Kisan Laghubitta Bittiya Sanstha)"],
        "counterparty": "Jalpa Samudayik Laghubitta",
        "evidence": [
            {"doc": "64670", "kind": "mou_signing",
             "field": "mou_signed",
             "bs": "2080-04-09", "ad": "2023-07-24",
             "raw": "मिति २०८०/०४/०९ गते अपरान्ह ५.०० बजे हस्ताक्षर"},
            {"doc": "64670", "field": "letter_date",
             "bs": "2080-04-10", "ad": "2023-07-25",
             "raw": "च.नं.:.6८82/२०८०/८१ मिति : २०८०/०४/१०"},
            {"doc": "66007", "kind": "final_mou_intimation",
             "field": "mou_signing",
             "raw_date": "2050/93/95 (OCR-corrupted; INVALID_BS_DATE "
                         "flag in bs_ad_audit — needs page-image review)"},
        ],
        "unresolved": [
            "share swap ratio: NOT present in held docs (MOU "
            "intimations only; scheme/SEBON approval not held)",
            "effective/integrated-operation dates: not evidenced",
            "successor security identity unclear (MATRI field "
            "appears erroneous)",
        ],
        "status": "BLOCKED_EXTERNAL for ratio/effective dates — "
                  "only MOU-signing evidence held",
    },
    "GMFIL_RATIO_CONFLICT": {
        "see": "p_agent4_ratio_review_notes_2026-12-03.json",
        "summary": "FY2078/79 two declarations 6d apart: "
                   "(cash 0.37, bonus 7.0) then revised (0.34, 6.5); "
                   "revised = 650% bonus pending page review",
    },
}


def main():
    out = {
        "artifact": "p_agent4_case_verification_notes",
        "generated": "2026-12-03", "agent": 4,
        "task": "priority case verification (NIMB, KLBSL, GMFIL)",
        "cases": CASES,
        "semantics": "UNVERIFIED_OCR_REVIEW candidates with page/line "
                     "bindings; BS->AD via nepali_date_converter; "
                     "integrated-operation != trading resumption; "
                     "no ratios computed into adjustment factors.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("wrote", OUT.name)


if __name__ == "__main__":
    main()
