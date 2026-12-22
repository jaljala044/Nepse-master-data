"""Session-calendar extension evidence from the HF indices archive.

Reads data/staging/hf_indices/*.csv.gz (urekmazino69/Nepse-floorsheet-and-
indices, indices/ 1997-07-20..2026-08-26) and joins each recorded trading
date against the pinned session-calendar feed. Emits review-only
derived evidence: HF index presence is NOT a verified session — upstream
calendar adjudication must promote any date. No calendar mutation, no
admission.
"""
import argparse
import csv
import datetime
import gzip
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

SESSIONS = "evidence/admission_evidence_sessions_2026-11-29.csv"
HF_DIR = "data/staging/hf_indices"
OUT_FIELDS = ["date", "hf_index_rows", "hf_any_turnover", "hf_nepse_close",
              "hf_weekday", "session_plausibility", "calendar_status",
              "extension_classification"]

# Nepal's trading week is Sunday-Thursday; Friday/Saturday index files are
# anomalies requiring review (observed: 33 Friday files all in 2026, 1 Saturday).
NEPAL_TRADING_WEEKDAYS = {"Sun", "Mon", "Tue", "Wed", "Thu"}


def parse_day(path):
    rows = list(csv.DictReader(gzip.open(path, "rt", encoding="utf-8-sig")))
    turnover = False
    close = ""
    for r in rows:
        try:
            if float(r.get("turnover_values") or 0) > 0:
                turnover = True
        except ValueError:
            pass
        sector = (r.get("sector") or "").strip().lower()
        if "nepse" in sector and "index" in sector and r.get("close"):
            close = r["close"]
    return len(rows), turnover, close


def run(root, stamp):
    root = Path(root)
    calendar = {}
    for r in csv.DictReader(io.StringIO((root / SESSIONS).read_text(encoding="utf-8-sig"))):
        calendar[r["trade_date"]] = r["status"]

    hf_dir = root / HF_DIR
    files = sorted(hf_dir.glob("*.csv.gz"))
    out_rows = []
    classes = Counter()
    skipped = 0
    for path in files:
        day = path.name[:10]
        try:
            n_rows, turnover, close = parse_day(path)
        except (OSError, EOFError, csv.Error):
            skipped += 1
            continue
        weekday = datetime.date.fromisoformat(day).strftime("%a")
        plausibility = ("NEPAL_TRADING_WEEKDAY" if weekday in NEPAL_TRADING_WEEKDAYS
                        else "NON_TRADING_WEEKDAY_ANOMALY_REVIEW")
        status = calendar.get(day, "NOT_IN_CALENDAR")
        if status == "VERIFIED_OPEN" or status == "VERIFIED_EXCEPTIONAL_OPEN":
            cls = "MATCH_VERIFIED_OPEN"
        elif status == "PROJECT_ACCEPTED_OPEN":
            cls = "UPGRADE_CANDIDATE_PROJECT_ACCEPTED"
        elif status in ("VERIFIED_CLOSED", "VERIFIED_EXCEPTIONAL_CLOSED"):
            cls = "CONFLICT_INDEX_VS_CALENDAR_REVIEW"
        elif status == "NOT_IN_CALENDAR":
            cls = "PRE_CALENDAR_COVERAGE" if day < "2012-01-01" else "CALENDAR_GAP_REVIEW"
        else:
            cls = "UNMAPPED_STATUS_REVIEW"
        classes[cls] += 1
        out_rows.append({
            "date": day, "hf_index_rows": n_rows, "hf_any_turnover": turnover,
            "hf_nepse_close": close, "hf_weekday": weekday,
            "session_plausibility": plausibility, "calendar_status": status,
            "extension_classification": cls,
        })

    out_path = root / f"evidence/session_calendar_extension_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=OUT_FIELDS)
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    out_path.write_bytes(data)

    summary = {
        "kind": "session_calendar_extension_evidence",
        "stamp": stamp,
        "source": "huggingface:urekmazino69/Nepse-floorsheet-and-indices indices/",
        "hf_files": len(files), "parsed": len(out_rows), "skipped": skipped,
        "classes": dict(classes),
        "calendar_feed": SESSIONS,
        "admitted_records": 0,
        "note": "Review-only. HF index files evidence that NEPSE published index values on a date; upstream session-calendar adjudication is required before any status change. Index presence does not prove every security traded. turnover_values is only populated from ~2015-02; pre-2015 files carry flat OHLC index fixings (open=high=low=close) with absolute/percentage change, so hf_any_turnover=False is expected there and is not evidence of a non-session. Nepal's trading week is Sunday-Thursday; Friday/Saturday files are flagged session_plausibility=NON_TRADING_WEEKDAY_ANOMALY_REVIEW.",
    }
    sum_path = root / f"evidence/session_calendar_extension_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(out_path.relative_to(root)), "summary": str(sum_path.relative_to(root)),
            "parsed": len(out_rows), "classes": dict(classes)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
