"""P10 — daily 5PM NPT collection orchestrator (master-data side).

Run once per day after NEPSE close (>=17:00 NPT). Behaviour:

1. Resolve "today" in Asia/Kathmandu.
2. Gate on calendar/trading_calendar.csv session_status:
   - VERIFIED_OPEN / VERIFIED_EXCEPTIONAL_OPEN -> collect
   - VERIFIED_CLOSED etc. -> write SKIPPED report, exit 0
   - date beyond calendar coverage -> write UNRESOLVED report, exit 0
3. For open sessions, attempt per-source collection and record status:
   - yonepse floorsheet: raw.githubusercontent.com/Shubhamnpk/
     yonepse/main/data/floor_sheet/daily/YYYY-MM-DD.json ->
     data/staging/yonepse_floorsheet_tail/ (same layout as backfill)
   - aabishkar2 / menace OHLCV: per-symbol CSVs are bulk-history files;
     only re-fetched upstream — recorded as DEFERRED_UPSTREAM
   - HF floorsheet dataset: snapshot pinned at 2026-08-26, cannot serve
     new dates -> recorded SKIPPED_STALE_SOURCE
4. Emit reports/daily_collection_YYYY-MM-DD.json with per-source
   status, bytes fetched, sha256, and next-step hints.

This script does NOT promote anything into verified/ — collected raw
files land in data/staging/ for the normal verification pipeline.
Schedule via cron/launchd at 17:05 NPT on trading days, e.g.:
  5 11 * * * /usr/bin/python3 .../tools/daily_collection.py  # UTC offset
  (NPT = UTC+5:45 -> 17:05 NPT = 11:20 UTC same day)
"""
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAL = ROOT / "calendar/trading_calendar.csv"
TAIL_DIR = ROOT / "data/staging/yonepse_floorsheet_tail"
REPORT_DIR = ROOT / "reports"
NPT = timezone(timedelta(hours=5, minutes=45))

YONEPSE_URL = ("https://raw.githubusercontent.com/Shubhamnpk/yonepse/"
               "main/data/floor_sheet/daily/{d}.json")
SRIJAN_URL = ("https://raw.githubusercontent.com/srijankarki07/"
              "nepse-data/main/data/daily/{y}/{d}.csv")
SRIJAN_DIR = ROOT / "data/staging/srijan_nepse_data/daily"
OPEN_STATUSES = {"VERIFIED_OPEN", "VERIFIED_EXCEPTIONAL_OPEN",
                 "PROJECT_ACCEPTED_OPEN"}
UA = {"User-Agent": "nepse-master-data-daily/1.0"}


def npt_today():
    return datetime.now(NPT).date().isoformat()


def session_status(day):
    if not CAL.exists():
        return "NO_CALENDAR", None
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = r.get("date") or r.get("trade_date") or ""
            if d[:10] == day:
                return (r.get("session_status") or
                        r.get("status") or "").strip().upper(), r
    return "NOT_IN_CALENDAR", None


def fetch_yonepse(day):
    TAIL_DIR.mkdir(parents=True, exist_ok=True)
    out = TAIL_DIR / f"{day}.json"
    if out.exists() and out.stat().st_size > 0:
        return {"status": "ALREADY_PRESENT", "path": str(out)}
    url = YONEPSE_URL.format(d=day)
    try:
        # curl matches the existing dl_*.sh fetchers (system certs work
        # where urllib's certifi chain fails on this host)
        import subprocess
        proc = subprocess.run(
            ["curl", "-gsSL", "--retry", "2", "--connect-timeout", "20",
             "-H", "User-Agent: nepse-master-data-daily/1.0",
             url, "-o", str(out)],
            capture_output=True, timeout=60)
        if proc.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            out.unlink(missing_ok=True)
            return {"status": "FETCH_FAILED",
                    "error": (proc.stderr or b"").decode()[:200] or
                             f"curl rc={proc.returncode}"}
        body = out.read_bytes()
        return {"status": "FETCHED", "path": str(out), "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest()}
    except Exception as e:  # noqa: BLE001 - report, don't crash batch
        return {"status": "FETCH_FAILED", "error": str(e)[:200]}


def fetch_srijan(day):
    """srijankarki07/nepse-data daily EOD file (all symbols, one CSV)."""
    SRIJAN_DIR.mkdir(parents=True, exist_ok=True)
    out = SRIJAN_DIR / day[:4] / f"{day}.csv"
    if out.exists() and out.stat().st_size > 0:
        return {"status": "ALREADY_PRESENT", "path": str(out)}
    url = SRIJAN_URL.format(y=day[:4], d=day)
    try:
        import subprocess
        out.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            ["curl", "-gsSL", "--retry", "2", "--connect-timeout", "20",
             "-A", "nepse-master-data-daily/1.0", url, "-o", str(out)],
            capture_output=True, timeout=60)
        if proc.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            out.unlink(missing_ok=True)
            return {"status": "FETCH_FAILED",
                    "error": (proc.stderr or b"").decode()[:200] or
                             f"curl rc={proc.returncode}",
                    "note": "404 expected on non-session days / before "
                            "repo's first backfill date"}
        body = out.read_bytes()
        return {"status": "FETCHED", "path": str(out), "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest()}
    except Exception as e:  # noqa: BLE001
        return {"status": "FETCH_FAILED", "error": str(e)[:200]}


def main():
    day = npt_today()
    status, row = session_status(day)
    report = {
        "generated_at_npt": datetime.now(NPT).isoformat(),
        "trade_date": day,
        "session_status": status,
        "calendar_row": row,
        "collections": {},
    }
    if status in OPEN_STATUSES:
        report["collections"]["yonepse_floorsheet"] = fetch_yonepse(day)
        report["collections"]["srijan_ohlcv"] = fetch_srijan(day)
        report["collections"]["hf_floorsheet"] = {
            "status": "SKIPPED_STALE_SOURCE",
            "note": "HF dataset pinned at 2026-08-26 snapshot"}
        report["collections"]["aabishkar2_ohlcv"] = {
            "status": "DEFERRED_UPSTREAM",
            "note": "bulk-history GitHub CSVs; refresh owned by scanner-pro"}
        report["collections"]["menace_ohlcv"] = {
            "status": "DEFERRED_UPSTREAM"}
        report["collections"]["official_today_price"] = {
            "status": "DEFERRED_UPSTREAM",
            "note": "nepse_official_* tools in scanner-pro own live API"}
    elif status == "NOT_IN_CALENDAR":
        report["note"] = ("date beyond calendar coverage or non-session; "
                          "extend calendar/trading_calendar.csv first")
    else:
        report["note"] = "non-trading day per calendar; no collection"

    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / f"daily_collection_{day}.json"
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({"trade_date": day, "session_status": status,
                      "report": str(out)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
