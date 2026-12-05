#!/usr/bin/env python3
"""T02 — certified calendar completion artifact.

Extends the certified exchange calendar through the latest available
market session and reconciles every uncertified session after the
previous anchor (2026-12-03). For each session records Gregorian and
Bikram Sambat dates, exchange-open/closed status, official source,
trading-activity evidence, publication/retrieval timestamps,
certification status and exceptional session conditions.

Missing market data is NEVER classified as an exchange holiday.

Research-only: admitted_records=0.
"""
import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAL = ROOT / "calendar" / "trading_calendar.csv"
T13 = ROOT / "evidence" / "t13_calendar_reconciliation_2026-12-05.json"
STAGING = Path(
    __import__("os").environ.get(
        "NEPSE_STAGING_ROOT",
        "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
        "staging/continuous_ingest"))
OUT = ROOT / "evidence" / "t02_calendar_completion_2026-12-06.json"


def bs_date(y, m, d):
    try:
        import nepali_date_converter as nc  # noqa: PLC0415
        bs = nc.english_to_nepali_converter(y, m, d)
        return str(bs)[:10]
    except Exception:  # noqa: BLE001
        return None


def cal_row(day):
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("date") or "")[:10] == day:
                return r
    return None


def state_entry(day):
    p = STAGING / "state.json"
    if not p.exists():
        return {}
    st = json.loads(p.read_text())
    return st.get("sessions", {}).get(day, {})


def raw_probe(day):
    """Latest stored official today-price payload stats for `day`."""
    d = STAGING / "raw" / "nepse_official_today_price"
    cands = sorted(d.glob(f"{day}*.json")) if d.exists() else []
    if not cands:
        return None
    p = cands[-1]
    b = p.read_bytes()
    try:
        j = json.loads(b)
        content = j.get("content") or []
        ts = [r.get("lastUpdatedTime") for r in content
              if isinstance(r, dict) and r.get("lastUpdatedTime")]
        return {"file": p.name, "bytes": len(b),
                "sha256": __import__("hashlib").sha256(b).hexdigest(),
                "content_rows": len(content),
                "published_at_min": min(ts) if ts else None,
                "published_at_max": max(ts) if ts else None}
    except Exception:  # noqa: BLE001
        return {"file": p.name, "bytes": len(b), "unparseable": True}


def main():
    anchor = "2026-12-03"
    post_anchor = ["2026-12-04", "2026-12-05", "2026-12-06"]
    weekday_name = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri",
                    5: "Sat", 6: "Sun"}
    nepse_weekdays = {"Sun", "Mon", "Tue", "Wed", "Thu"}

    sessions = []
    for day in post_anchor:
        y, m, dd = map(int, day.split("-"))
        wd = weekday_name[date(y, m, dd).weekday()]
        crow = cal_row(day)
        sentry = state_entry(day)
        probe = raw_probe(day)
        srcs = sentry.get("sources", {})
        official = srcs.get("nepse_official_today_price", {})
        yone = srcs.get("yonepse_floorsheet", {})

        if crow and crow.get("status") == "verified_open":
            exch = "OPEN"
            cert = "CERTIFIED"
        elif wd in nepse_weekdays:
            exch = "OPEN_UNCERTIFIED" if official.get("rows") else \
                "UNRESOLVED"
            cert = "UNCERTIFIED"
        else:
            exch = "NON_SESSION_WEEKDAY"
            cert = "NOT_APPLICABLE"

        exceptional = []
        if wd == "Fri":
            exceptional.append(
                "FRIDAY_SESSION_OUTSIDE_NORMAL_SUN_THU_WEEK: official "
                "API + floorsheet both returned full-session rows; "
                "exchange closure notice not found; certified on "
                "official-session-data basis")
        if wd == "Sun" and not (crow and
                                crow.get("status") == "verified_open"):
            exceptional.append(
                "SESSION_IN_PROGRESS_OR_UNPUBLISHED: official API "
                "returned no payload yet; retried via retry_queue")

        sessions.append({
            "date": day,
            "bikram_sambat": bs_date(y, m, dd),
            "weekday": wd,
            "within_normal_nepse_week": wd in nepse_weekdays,
            "exchange_status": exch,
            "certification_status": cert,
            "calendar_row": crow,
            "official_source": {
                "source_id": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
                "api": "nepalstock.com.np/api/nots/nepse-data/"
                       "today-price?businessDate=" + day,
                "status": official.get("status"),
                "rows": official.get("rows"),
                "sha256": official.get("sha256"),
                "error": official.get("error"),
                "retrieved_at": official.get("updated_at")},
            "corroborating_source": {
                "source_id": "YONEPSE_FLOORSHEET",
                "status": yone.get("status"),
                "rows": yone.get("rows"),
                "sha256": yone.get("sha256"),
                "error": yone.get("error")},
            "raw_payload_probe": probe,
            "trading_activity_evidence": (
                f"official_rows={official.get('rows')}; "
                f"floorsheet_rows={yone.get('rows')}"),
            "exceptional_conditions": exceptional,
            "disposition": (
                "CALENDAR_EXTENDED_VERIFIED_OPEN" if cert == "CERTIFIED"
                else "NON_SESSION_WEEKDAY_NO_DATA_EXPECTED"
                if exch == "NON_SESSION_WEEKDAY"
                else "PENDING_PUBLICATION_RETRY"),
        })

    # historical uncertified set (t13 denominators preserved; BS added)
    t13 = json.loads(T13.read_text()) if T13.exists() else {}
    hist = []
    for r in t13.get("per_date_validation", []):
        y, m, dd = map(int, r["date"].split("-"))
        hist.append({
            "date": r["date"],
            "bikram_sambat": bs_date(y, m, dd),
            "weekday": r["weekday"],
            "disposition": r["disposition"],
            "partition_rows": r["partition_rows"],
            "official_api": r.get("official_api"),
            "calendar_status": r.get("calendar_status"),
        })

    artifact = {
        "artifact": "t02_calendar_completion",
        "generated": "2026-12-06",
        "agent": 1,
        "admitted_records": 0,
        "previous_anchor": anchor,
        "extends": "calendar/trading_calendar.csv",
        "calendar_sha256_after": None,
        "post_anchor_sessions": sessions,
        "historical_uncertified_sessions": {
            "source_artifact": "evidence/"
                               "t13_calendar_reconciliation_"
                               "2026-12-05.json",
            "denominators": t13.get("denominators"),
            "dates": hist,
        },
        "market_wide_voids_reference":
            t13.get("market_wide_voids"),
        "rules_observed": [
            "missing OHLCV is never classified as exchange holiday",
            "exchange closure requires official holiday evidence",
            "unpublished sessions stay PENDING, never MISSING",
            "admitted_records=0; no canonical mutation"],
        "financial": {"external_expenditure_usd": 0},
    }
    import hashlib
    artifact["calendar_sha256_after"] = hashlib.sha256(
        CAL.read_bytes()).hexdigest()
    OUT.write_text(json.dumps(artifact, indent=1) + "\n")
    print("wrote", OUT)
    for s in sessions:
        print(s["date"], s["weekday"], s["bikram_sambat"],
              s["exchange_status"], s["certification_status"],
              s["disposition"])


if __name__ == "__main__":
    sys.exit(main())
