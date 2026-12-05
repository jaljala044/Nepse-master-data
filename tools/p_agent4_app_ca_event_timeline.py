#!/usr/bin/env python3
"""Agent-4: effective-dated CA event timeline from NEPSE-app filings.

Normalizes all 2,168 dividend/agm application records into a per-symbol
event timeline: fiscal year, AGM date, book-close date, cash/bonus/right
ratios, ISIN, face value, filing window, and linked document references.

This is the structured backbone for Agent 1 CA-conflict adjudication,
Agent 3 entitlement accounting and Agent 8 canonical clearance —
DECLARED_UNATTESTED application filings, not certified events.

Emits evidence/p_agent4_app_ca_event_timeline_2026-12-03.json
admitted_records=0.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p_agent4_app_ca_conflict_join import (  # noqa: E402
    BODY_DATE, FY_RE, parse_body_date)

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
OUT = EV / "p_agent4_app_ca_event_timeline_2026-12-03.json"


def norm_record(r):
    body = r.get("news_body") or ""
    ev = {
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
        ev["fiscal_year"] = f"{m.group(1)}-{m.group(2)}"
    an = r.get("agm_notice") or {}
    if isinstance(an, dict):
        for k, label in (("agmDate", "agm_date"),
                         ("bookCloseDate", "book_close_date")):
            v = an.get(k)
            if v:
                ev["dates"][label] = {"iso": str(v)[:10],
                                      "raw": str(v),
                                      "parse": "structured_field"}
        ev["agm_notice"] = {k: an.get(k) for k in
                            ("agmType", "agmNo", "venue", "remarks",
                             "activeStatus") if an.get(k) is not None}
    for label, a, b, y in BODY_DATE.findall(body):
        key = label.strip().lower().replace(" ", "_")
        if key in ev["dates"]:
            continue
        ev["dates"][key] = {"raw": f"{a}/{b}/{y}",
                            **parse_body_date(a, b, y)}
    dn = r.get("dividends_notice") or {}
    if dn:
        ev["ratios"] = {
            "fyName": dn.get("fyName"),
            "fyNameNepali": dn.get("fyNameNepali"),
            "cashDividend": dn.get("cashDividend"),
            "bonusShare": dn.get("bonusShare"),
            "rightShare": dn.get("rightShare"),
            "activeStatus": dn.get("activeStatus"),
        }
    if isinstance(an, dict) and an:
        ar = {"source": "agm_notice",
              "cashDividend": an.get("cashDividend"),
              "bonusShare": an.get("bonusShare"),
              "rightShare": an.get("rightShare")}
        if ar["cashDividend"] or ar["bonusShare"] or ar["rightShare"]:
            ev.setdefault("ratio_sources", []).append(ar)
    return ev


def main():
    by_sym = defaultdict(list)
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        by_sym[r["symbol"]].append(norm_record(r))

    # sort events per symbol by added_date
    for sym in by_sym:
        by_sym[sym].sort(key=lambda e: e.get("added_date") or "")

    symbols = {}
    for sym, evs in sorted(by_sym.items()):
        symbols[sym] = {
            "n_events": len(evs),
            "isin": next((e["isin"] for e in evs if e["isin"]), None),
            "events": evs,
        }

    out = {
        "artifact": "p_agent4_app_ca_event_timeline",
        "generated": "2026-12-03", "agent": 4,
        "task": "effective-dated CA timeline from NEPSE-app filings",
        "source": "p_agent4_nepse_app_ca_records_2026-12-02.jsonl "
                   "+ fetchFiles document references",
        "symbols": len(symbols),
        "events": sum(s["n_events"] for s in symbols.values()),
        "symbol_events": symbols,
        "semantics": "DECLARED_UNATTESTED application filings. Book-close "
                     "dates are filing-declared, not exchange-certified. "
                     "Ambiguous body dates expose both candidates. "
                     "Ratio units UNVERIFIED: cashDividend appears to be "
                     "percent (GMFIL 0.37 matches OCR '0.37% dividend') "
                     "while bonusShare appears to be shares-per-share "
                     "(GMFIL 7.0 matches OCR '700% bonus' = 7:1); "
                     "must be confirmed against notice PDFs before any "
                     "adjustment factor is computed.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print("symbols", len(symbols), "events",
          out["events"])


if __name__ == "__main__":
    main()
