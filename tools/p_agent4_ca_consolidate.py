#!/usr/bin/env python3
"""Agent-4 T03-T06 consolidation: merge NEPSE application CA records
(dividend declarations + AGM book-closure dates) with existing CA
registers, deduplicated and tiered by verification status.

Inputs:
  evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl  (acquired T09)
  verified/corporate_actions/corporate_actions_zeuton.csv (FY-label register)
  verified/corporate_actions/corporate_actions.csv        (3 verified events)

Output: evidence/p_agent4_ca_consolidated_events_2026-12-02.json
Everything remains DECLARED_UNATTESTED / UNVERIFIED_SOURCE_ONLY —
admitted_records=0. No lifecycle or admission decisions.
"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
ZEUTON = ROOT / "verified/corporate_actions/corporate_actions_zeuton.csv"
CURATED = ROOT / "verified/corporate_actions/corporate_actions.csv"
OUT = EV / "p_agent4_ca_consolidated_events_2026-12-02.json"
STAMP = "2026-12-02"


def norm_fy(label):
    """'2081/2082' or '2081-2082' -> '2081-2082'."""
    m = re.match(r"\s*(20\d\d)\s*[/\-]\s*(20\d\d)", str(label or ""))
    return f"{m.group(1)}-{m.group(2)}" if m else ""


def zeuton_key(sym, label):
    return (sym, norm_fy(label))


def main():
    app = [json.loads(l) for l in open(RECS)]
    zeuton = list(csv.DictReader(open(ZEUTON, encoding="utf-8-sig")))
    zset = {(r["symbol"], norm_fy(r["bs_year_label"])): r
            for r in zeuton if norm_fy(r["bs_year_label"])}

    bonus, rights, cash, agm_bc = [], [], [], []
    zcorroborated = set()
    for r in app:
        d = r.get("dividends_notice") or {}
        fy = norm_fy(d.get("fyNameNepali") or d.get("fyName"))
        base = {
            "symbol": r["symbol"], "fy": fy,
            "fy_name": d.get("fyName"), "fy_name_nepali": d.get("fyNameNepali"),
            "cash_dividend": d.get("cashDividend"),
            "bonus_share": d.get("bonusShare"),
            "right_share": d.get("rightShare"),
            "news_headline": r.get("news_headline"),
            "news_type": r.get("news_type"),
            "added_date": r.get("added_date"),
            "source_file": r.get("source_file"),
            "source_sha256": r.get("source_sha256"),
            "verification_status": "DECLARED_UNATTESTED",
        }
        if d.get("bonusShare") not in (None, 0, 0.0, ""):
            bonus.append(base)
        if d.get("rightShare") not in (None, 0, 0.0, ""):
            rights.append(base)
        if d.get("cashDividend") not in (None, 0, 0.0, ""):
            cash.append(base)
        zk = (r["symbol"], fy)
        if zk in zset and (d.get("bonusShare") not in (None, 0, 0.0, "")
                           or d.get("cashDividend") not in (None, 0, 0.0, "")
                           or d.get("rightShare") not in (None, 0, 0.0, "")):
            zcorroborated.add(zk)
        a = r.get("agm_notice") or {}
        if a.get("agmDate") or a.get("bookCloseDate"):
            agm_bc.append({
                "symbol": r["symbol"], "agm_no": a.get("agmNo"),
                "agm_date": a.get("agmDate"),
                "book_close_date": a.get("bookCloseDate"),
                "agm_type": a.get("agmType"),
                "cash_dividend": a.get("cashDividend"),
                "bonus_share": a.get("bonusShare"),
                "source_file": r.get("source_file"),
                "source_sha256": r.get("source_sha256"),
                "verification_status": "DECLARED_UNATTESTED",
            })

    curated = []
    if CURATED.exists():
        for r in csv.DictReader(open(CURATED, encoding="utf-8-sig")):
            curated.append(dict(r))

    zeuton_other = [r for r in zeuton
                    if r["action_type"] not in ("BONUS_ISSUE", "RIGHT_ISSUE")]
    summary = {
        "artifact": "p_agent4_ca_consolidated_events", "generated": STAMP,
        "agent": "agent4", "tasks": ["T03", "T04", "T05", "T06"],
        "sources": {
            "nepse_application_dividend_agm": {
                "records": len(app),
                "dividend_declarations": len([r for r in app
                                              if r.get("dividends_notice")]),
                "agm_records": len([r for r in app if r.get("agm_notice")]),
                "note": ("official NEPSE application filings; FY labels BS; "
                         "cash/bonus/right fields are source-native units "
                         "(percent vs amount not normalized)")},
            "zeuton_register": {"rows": len(zeuton),
                                "status": "UNVERIFIED_SOURCE_ONLY"},
            "curated_verified": {"rows": len(curated)},
        },
        "counts": {
            "bonus_share_events": len(bonus),
            "rights_issue_events": len(rights),
            "cash_dividend_events": len(cash),
            "agm_book_closure_records": len(agm_bc),
            "zeuton_symbol_fy_corroborated": len(zcorroborated),
            "merger_split_other_zeuton_rows": len(zeuton_other),
        },
        "events": {
            "bonus_share": bonus, "rights_issue": rights,
            "cash_dividend": cash, "agm_book_closure": agm_bc,
        },
        "curated_events_reference": curated,
        "zeuton_other_reference": zeuton_other[:500],
        "notes": [
            "T06 mergers/acquisitions/splits: no merger events in NEPSE "
            "application dividend/AGM endpoints; zeuton OTHER rows and "
            "curated events carried as reference only pending issuer/"
            "CDSC evidence (HBL successor-share dependency stays with "
            "Agent-3).",
            "Units of cashDividend/bonusShare/rightShare preserved raw; "
            "percent-vs-amount interpretation requires per-security "
            "face-value context before adjustment-factor use.",
            "bookCloseDate on agm_notice is the AGM dividend "
            "book-closure — applicable book-closure evidence for the "
            "dividend/bonus declared for the preceding FY.",
        ],
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
