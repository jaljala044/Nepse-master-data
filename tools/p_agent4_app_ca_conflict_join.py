#!/usr/bin/env python3
"""Agent-4: join NEPSE-app CA records onto Agent 1's 667 restricted
P355 records.

Source: evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl
(2,168 application-filing records, 307 symbols, source_sha256-bound).

For every still-restricted P355 record, attach that symbol's app
records with parsed fields:
  - fiscal year, AGM date, book-close date (from news_body)
  - cash/bonus/right ratios (dividends_notice)
  - added/expiry dates, ISIN, face value
  - document filePaths + encryptedIds for optional PDF recovery

Date parsing is conservative: bodies mix DD/MM/YYYY and MM/DD/YYYY;
unparseable or ambiguous dates are kept raw and flagged, never guessed.

Emits evidence/p_agent4_app_ca_conflict_join_2026-12-03.json
admitted_records=0. All records remain DECLARED_UNATTESTED filings.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
P355 = Path("/private/tmp/p355.json")
OUT = EV / "p_agent4_app_ca_conflict_join_2026-12-03.json"

BODY_DATE = re.compile(
    r"(AGM Date|Book Close Date|Dividend Date|Record Date)\s*:\s*"
    r"(\d{1,2})/(\d{1,2})/(\d{4})", re.I)
FY_RE = re.compile(r"Fiscal Year\s*:\s*(\d{4})\s*-\s*(\d{4})")


def parse_body_date(a, b, y):
    """Return (iso, flag). DD/MM if a>12, MM/DD if b>12, else ambiguous."""
    a, b, y = int(a), int(b), int(y)
    if a > 12:
        return {"iso": f"{y:04d}-{b:02d}-{a:02d}", "parse": "dd_mm"}
    if b > 12:
        return {"iso": f"{y:04d}-{a:02d}-{b:02d}", "parse": "mm_dd"}
    if a == b:
        return {"iso": f"{y:04d}-{a:02d}-{b:02d}", "parse": "dd_mm_eq_mm_dd"}
    # corpus convention is ~94% MM/DD (US-style NEPSE app bodies) but
    # 96 DD/MM cases exist — expose both, prefer neither.
    return {"iso": None, "parse": "AMBIGUOUS_DD_MM_VS_MM_DD",
            "candidates": {
                "mm_dd": f"{y:04d}-{a:02d}-{b:02d}",
                "dd_mm": f"{y:04d}-{b:02d}-{a:02d}"}}


def parse_record(r):
    body = r.get("news_body") or ""
    out = {
        "application_id": r.get("application_id"),
        "kind": r.get("kind"),
        "news_type": r.get("news_type"),
        "added_date": r.get("added_date"),
        "expiry_date": r.get("expiry_date"),
        "source_sha256": r.get("source_sha256"),
        "isin": (r.get("security") or {}).get("isin"),
        "face_value": (r.get("security") or {}).get("face_value"),
        "fiscal_year": None,
        "dates": {},
        "ratios": None,
        "documents": [
            {"filePath": d.get("filePath"),
             "encryptedId": d.get("encryptedId"),
             "submittedDate": d.get("submittedDate")}
            for d in (r.get("documents") or [])],
        "verification_status": "DECLARED_UNATTESTED",
    }
    m = FY_RE.search(body)
    if m:
        out["fiscal_year"] = f"{m.group(1)}-{m.group(2)}"
    # structured notice sub-objects carry ISO dates + ratios directly
    an = r.get("agm_notice") or {}
    if isinstance(an, dict):
        for k, label in (("agmDate", "agm_date"),
                         ("bookCloseDate", "book_close_date")):
            v = an.get(k)
            if v:
                out["dates"][label] = {"iso": str(v)[:10],
                                       "raw": str(v),
                                       "parse": "structured_field"}
        out["agm_notice"] = {k: an.get(k) for k in
                             ("agmType", "agmNo", "venue", "remarks",
                              "activeStatus") if an.get(k) is not None}
    for label, a, b, y in BODY_DATE.findall(body):
        key = label.strip().lower().replace(" ", "_")
        if key in out["dates"]:
            continue  # structured field wins over body text
        parsed = parse_body_date(a, b, y)
        out["dates"][key] = {"raw": f"{a}/{b}/{y}", **parsed}
    dn = r.get("dividends_notice") or {}
    if dn:
        out["ratios"] = {
            "fyName": dn.get("fyName"),
            "fyNameNepali": dn.get("fyNameNepali"),
            "cashDividend": dn.get("cashDividend"),
            "bonusShare": dn.get("bonusShare"),
            "rightShare": dn.get("rightShare"),
            "activeStatus": dn.get("activeStatus"),
        }
    # AGM notices carry their own distribution amounts
    if isinstance(an, dict) and an:
        ar = {"source": "agm_notice",
              "cashDividend": an.get("cashDividend"),
              "bonusShare": an.get("bonusShare"),
              "rightShare": an.get("rightShare")}
        if ar["cashDividend"] or ar["bonusShare"] or ar["rightShare"]:
            out.setdefault("ratio_sources", []).append(ar)
    return out


def main():
    recs = [json.loads(l) for l in RECS.read_text().splitlines() if l.strip()]
    by_sym = defaultdict(list)
    for r in recs:
        by_sym[r["symbol"]].append(parse_record(r))

    p355 = json.loads(P355.read_text())
    restricted = [r for r in p355["records"]
                  if not r.get("factually_eligible_after")]

    joins = []
    stats = defaultdict(int)
    for r in restricted:
        sym = r["symbol"]
        app = by_sym.get(sym, [])
        has_bc = any("book_close_date" in a["dates"] for a in app)
        has_ratio = any(a["ratios"] or a.get("ratio_sources")
                        for a in app)
        if not app:
            cls = "NO_APP_RECORD"
        elif has_bc and has_ratio:
            cls = "BOOK_CLOSE_AND_RATIO_PRESENT"
        elif has_bc:
            cls = "BOOK_CLOSE_PRESENT"
        elif has_ratio:
            cls = "RATIO_PRESENT_NO_BOOK_CLOSE"
        else:
            cls = "APP_RECORDS_NO_KEY_FIELDS"
        stats[cls] += 1
        joins.append({
            "date": r.get("date"), "symbol": sym,
            "security_id": r.get("security_id"),
            "resolution_class": r.get("resolution_class"),
            "triggering_stage_keys": r.get("triggering_stage_keys"),
            "join_class": cls,
            "app_records": app,
        })

    out = {
        "artifact": "p_agent4_app_ca_conflict_join",
        "generated": "2026-12-03", "agent": 4,
        "task": "join NEPSE-app CA filings onto 667 restricted P355 "
                "records",
        "source": "p_agent4_nepse_app_ca_records_2026-12-02.jsonl "
                   "(anonymous NEPSE app dividend/agm endpoints)",
        "restricted_records": len(restricted),
        "join_class_counts": dict(stats),
        "joins": joins,
        "semantics": "Application filings are DECLARED_UNATTESTED — "
                     "structured fields for Agent 1 adjudication, not "
                     "clearance. Ambiguous body dates flagged, not "
                     "guessed.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(dict(stats), indent=1), "of", len(restricted))


if __name__ == "__main__":
    main()
