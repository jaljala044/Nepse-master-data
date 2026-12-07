#!/usr/bin/env python3
"""Research-only join of the 196 P224 corporate-action evidence gaps.

Exact event dates from the verified register and secondary book-close candidates
are compared with the 196 discrepancy observations. Proximity is not causality.
"""
import csv
import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CANDIDATE_BOOK_CLOSES = [
    {
        "symbol": "LBBL", "fiscal_year": "2074/2075", "bonus_pct": "17.07",
        "book_close_date": "2019-08-07",
        "source_urls": [
            "https://nepselabs.com/stocks/LBBL",
            "https://bullhouseinvestment.com/stocks/LBBL",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2075/2076", "bonus_pct": "5",
        "book_close_date": "2020-01-08",
        "source_urls": [
            "https://www.sharesansar.com/newsdetail/lumbini-bikas-bank-to-convene-agm-on-poush-29-agenda-to-approve-15-cash-and-5-bonus-dividend",
            "https://www.sharesansar.com/newsdetail/last-day-to-grab-shares-of-lubmini-bikas-bank-to-be-eligible-for-20-dividend-agm-on-poush-29",
            "https://bullhouseinvestment.com/stocks/LBBL",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2076/2077", "bonus_pct": "7",
        "book_close_date": "2020-12-29",
        "source_urls": [
            "https://merolagani.com/AnnouncementDetail.aspx?id=36976",
            "https://bullhouseinvestment.com/stocks/LBBL",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2077/2078", "bonus_pct": "13",
        "book_close_date": "2021-12-13",
        "source_urls": [
            "https://merolagani.com/AnnouncementDetail.aspx?id=41029",
            "https://www.muktinathcapital.com/services/registrar-to-share-service",
            "https://bullhouseinvestment.com/stocks/LBBL",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2078/2079", "bonus_pct": "3",
        "book_close_date": "2022-12-28",
        "source_urls": [
            "https://merolagani.com/AnnouncementDetail.aspx?id=45944",
            "https://www.sharesansar.com/eventdetail/15th-general-meeting-notice-of-lbbl-2022-12-20",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2079/2080", "bonus_pct": "4",
        "book_close_date": "2024-01-02",
        "source_urls": [
            "https://merolagani.com/AnnouncementDetail.aspx?id=51718",
            "https://www.muktinathcapital.com/services/registrar-to-share-service",
        ],
    },
    {
        "symbol": "LBBL", "fiscal_year": "2080/2081", "bonus_pct": "3",
        "book_close_date": "2025-01-03",
        "source_urls": [
            "https://merolagani.com/AnnouncementDetail.aspx?id=56666",
            "https://www.sharesansar.com/eventdetail/price-adjusted-lbbl-2025-01-02",
            "https://www.muktinathcapital.com/services/registrar-to-share-service",
        ],
    },
]

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_calendar():
    status = {}
    with (ROOT / "calendar/trading_calendar.csv").open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            status[row["date"]] = row["status"]
    return status

def first_verified_open_after(book_close: str, calendar: dict[str, str]) -> str:
    d = date.fromisoformat(book_close)
    for offset in range(1, 16):
        candidate = (d + timedelta(days=offset)).isoformat()
        if calendar.get(candidate) == "verified_open":
            return candidate
    raise AssertionError(f"no verified open session found after book close {book_close}")

def load_candidate_events():
    calendar = read_calendar()
    events = []
    zeuton_actions = []
    with (ROOT / "verified/corporate_actions/corporate_actions_zeuton.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        for row in csv.DictReader(f):
            if row.get("symbol") in {"BNHC", "DORDI", "LBBL"}:
                zeuton_actions.append(row)
    zeuton_keys = set()
    for r in zeuton_actions:
        try:
            ratio = Decimal(r.get("ratio", "")).normalize()
        except InvalidOperation:
            continue
        zeuton_keys.add((r.get("symbol", ""), r.get("bs_year_label", ""), ratio))
    for row in CANDIDATE_BOOK_CLOSES:
        key = (row["symbol"], row["fiscal_year"], Decimal(row["bonus_pct"]).normalize())
        if key not in zeuton_keys:
            raise AssertionError(f"secondary candidate does not match pinned Zeuton row: {row}")
        event = dict(row)
        event["candidate_event_date"] = first_verified_open_after(row["book_close_date"], calendar)
        event["event_date_status"] = "CALENDAR_DERIVED_FROM_SECONDARY_BOOK_CLOSE"
        event["source_evidence_grade"] = "SECONDARY_ONLY_NOT_PRIMARY_NEpSE_NOTICE"
        event["source_status"] = "UNVERIFIED_SOURCE_ONLY"
        events.append(event)
    with (ROOT / "verified/corporate_actions/corporate_actions.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        for row in csv.DictReader(f):
            events.append({
                "symbol": row["symbol"],
                "fiscal_year": "",
                "bonus_pct": row.get("quantity_ratio", ""),
                "book_close_date": "",
                "candidate_event_date": row["event_date"],
                "event_type": row.get("event_type", ""),
                "source_urls": [row.get("source", "")],
                "event_date_status": "EXACT_DATE_IN_VERIFIED_CORPORATE_ACTION_REGISTER",
                "source_evidence_grade": "VERIFIED_REGISTER_ROW",
                "source_status": "VERIFIED_REGISTER_ROW",
                "notes": row.get("notes", ""),
            })
    return events, zeuton_actions

def build_register():
    with (EV / "p224_ca_attribution_register.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        source_rows = [r for r in csv.DictReader(f)
                       if r["verdict"] == "UNAVAILABLE_SOURCE_EVIDENCE"]
    events, zeuton_actions = load_candidate_events()
    out = []
    for row in source_rows:
        d = date.fromisoformat(row["date"])
        near = []
        for event in events:
            if event["symbol"] != row["symbol"]:
                continue
            ed = date.fromisoformat(event["candidate_event_date"])
            delta = (d - ed).days
            if abs(delta) <= 10:
                near.append({
                    "fiscal_year": event.get("fiscal_year", ""),
                    "event_type": event.get("event_type", "BONUS_CANDIDATE"),
                    "bonus_pct": event.get("bonus_pct", ""),
                    "book_close_date": event.get("book_close_date", ""),
                    "candidate_event_date": event["candidate_event_date"],
                    "delta_days": delta,
                    "event_date_status": event["event_date_status"],
                    "source_evidence_grade": event["source_evidence_grade"],
                    "source_status": event["source_status"],
                    "source_urls": event["source_urls"],
                })
        if any(x["source_status"] == "VERIFIED_REGISTER_ROW" for x in near):
            match_status = "VERIFIED_EVENT_PROXIMITY_ONLY_NOT_CAUSAL"
        elif near:
            match_status = "SECONDARY_BOOK_CLOSE_PROXIMITY_ONLY"
        else:
            match_status = "NO_AVAILABLE_EVENT_WITHIN_10_DAYS"
        out.append({
            "symbol": row["symbol"], "date": row["date"], "class": row["class"],
            "original_verdict": row["verdict"], "original_near_events": row["near_events"],
            "candidate_match_status": match_status,
            "candidate_events_json": json.dumps(near, sort_keys=True, separators=(",", ":")),
            "attribution_decision": "UNRESOLVED_NOT_ATTRIBUTED",
            "primary_nepse_notice_authenticated": "false",
            "price_adjustment_allowed": "false", "admitted_records": "0",
        })
    return out, events, zeuton_actions

def main():
    rows, events, zeuton_actions = build_register()
    if len(rows) != 196:
        raise AssertionError(f"expected 196 unavailable rows, got {len(rows)}")
    from collections import Counter
    counts = Counter(r["candidate_match_status"] for r in rows)
    by_symbol = Counter(r["symbol"] for r in rows)
    if counts["SECONDARY_BOOK_CLOSE_PROXIMITY_ONLY"] != 1 or counts["NO_AVAILABLE_EVENT_WITHIN_10_DAYS"] != 195:
        raise AssertionError(f"candidate join population changed: {dict(counts)}")
    fields = list(rows[0])
    out_path = EV / "p224_ca_196_research_register_2026-12-07.csv"
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary = {
        "task": "P224/196 corporate-action evidence-gap research",
        "generated": "2026-12-07",
        "input_rows": len(rows),
        "rows_by_symbol": dict(sorted(by_symbol.items())),
        "candidate_match_status_counts": dict(sorted(counts.items())),
        "candidate_event_count": len(events),
        "secondary_LBBL_book_close_candidates": len(CANDIDATE_BOOK_CLOSES),
        "zeuton_unverified_action_candidates_by_symbol": {
            sym: sorted({
                (r.get("event_type", ""), r.get("ratio", ""), r.get("bs_year_label", ""), r.get("detail_raw", ""))
                for r in zeuton_actions if r.get("symbol") == sym
            })
            for sym in ("BNHC", "DORDI", "LBBL")
        },
        "verified_corporate_action_register_events": sum(
            1 for e in events if e["source_status"] == "VERIFIED_REGISTER_ROW"
        ),
        "only_proximity_candidate": [
            r for r in rows if r["candidate_match_status"] == "SECONDARY_BOOK_CLOSE_PROXIMITY_ONLY"
        ],
        "decision": "196 rows remain UNRESOLVED_NOT_ATTRIBUTED; one secondary-source proximity candidate is not causal proof.",
        "controls": {
            "price_adjustment_allowed": False, "admitted_records": 0,
            "production": "HOLD", "ai_buy": "DISABLED",
        },
        "input_sha256": {
            "p224_ca_attribution_register.csv": sha(EV / "p224_ca_attribution_register.csv"),
            "corporate_actions.csv": sha(ROOT / "verified/corporate_actions/corporate_actions.csv"),
            "corporate_actions_zeuton.csv": sha(ROOT / "verified/corporate_actions/corporate_actions_zeuton.csv"),
            "trading_calendar.csv": sha(ROOT / "calendar/trading_calendar.csv"),
        },
        "source_note": "LBBL book-close dates are secondary-source candidates; first open session is calendar-derived. No primary NEPSE notice was authenticated for these seven historical events.",
    }
    summary_path = EV / "p224_ca_196_research_summary_2026-12-07.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "counts": dict(counts), "by_symbol": dict(by_symbol)}, indent=2))

if __name__ == "__main__":
    main()
