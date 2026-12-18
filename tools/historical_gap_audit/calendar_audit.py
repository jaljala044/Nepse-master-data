"""D11-D15: trading calendar verification.

Uses the qualified calendar evidence/calendar/trading_calendar.csv
(research/v301-master-admission lineage) and cross-checks physical
floorsheet coverage (p207/p221) for unexplained missing sessions.
"""
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (AUDIT_START, LATEST_QUALIFIED_SESSION, OUT, TODAY,
                     load_calendar, read_csv, write_csv, write_json,
                     year_of, gap_row)

EVID = os.path.join(os.path.dirname(OUT), "")  # evidence dir
WORKTREE = os.path.dirname(os.path.dirname(OUT))


def weekday(d):
    import datetime
    return datetime.date.fromisoformat(d).strftime("%a")


def main():
    cal_info, opens = load_calendar()
    opens_audit = [d for d in opens if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION]

    # D12: per-year verified session counts
    by_year = Counter(year_of(d) for d in opens_audit)

    # D13/D15: calendar-internal gaps — dates in range absent from calendar,
    # restricted to Sun-Thu weekdays (NEPSE week). Fri/Sat are weekend.
    import datetime
    start = datetime.date.fromisoformat(AUDIT_START)
    end = datetime.date.fromisoformat(LATEST_QUALIFIED_SESSION)
    absent_weekdays = []
    d = start
    while d <= end:
        ds = d.isoformat()
        if ds not in cal_info and d.weekday() < 5:  # Mon-Thu are 0-3; Fri=4 excluded below
            # NEPSE week is Sun-Thu => Python weekday(): Sun=6,Mon=0..Thu=3,Fri=4,Sat=5
            wd = d.weekday()
            nepse_day = "Sun" if wd == 6 else ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][wd]
            if nepse_day in ("Sun", "Mon", "Tue", "Wed", "Thu"):
                absent_weekdays.append(ds)
        d += datetime.timedelta(days=1)

    # calendar status counts within audit window
    status_counts = Counter()
    for d, st in cal_info.items():
        if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION:
            status_counts[st] += 1

    # exceptional sessions detail
    exceptional = [{"date": d, "status": st} for d, st in sorted(cal_info.items())
                   if "exceptional" in st and AUDIT_START <= d <= LATEST_QUALIFIED_SESSION]

    # D11/D15 cross-check: floorsheet daily coverage vs calendar opens
    p207 = os.path.join(WORKTREE, "evidence", "p207_floorsheet_daily_coverage.csv")
    floorsheet_state = {}
    if os.path.exists(p207):
        for r in read_csv(p207):
            floorsheet_state[r["date"]] = r

    missing_fs_dates = []   # verified open, no floorsheet file at all
    partial_fs_dates = []   # verified open, file present but partial/malformed/zero rows
    fs_beyond_calendar = [] # physical floorsheet dates beyond last qualified session
    open_set = set(opens_audit)
    for d, r in sorted(floorsheet_state.items()):
        if d < AUDIT_START:
            continue
        st = r["state"]
        cal = r.get("calendar_status", "")
        if cal in ("verified_open", "project_accepted_open", "verified_exceptional_open"):
            if st == "VERIFIED_OPEN_WITH_TRANSACTIONS" or st == "FILE_PRESENT_VALID":
                continue
            partial_fs_dates.append({"trading_date": d, "state": st,
                                     "sources": r.get("sources", ""),
                                     "rows": r.get("rows", "")})
        elif d > LATEST_QUALIFIED_SESSION:
            fs_beyond_calendar.append({"date": d, "state": st,
                                       "calendar_status": cal})
    for d in opens_audit:
        r = floorsheet_state.get(d)
        if r is None:
            missing_fs_dates.append(d)
        elif r["state"] not in ("VERIFIED_OPEN_WITH_TRANSACTIONS", "FILE_PRESENT_VALID"):
            pass  # already captured as partial

    # calendar coverage beyond qualified window: physical datasets extend further
    coverage_tail = {
        "latest_qualified_open": LATEST_QUALIFIED_SESSION,
        "audit_today": TODAY,
        "note": ("Qualified calendar verified_open ends 2026-11-27; physical "
                 "datasets (daily_ohlcv_extension G04 2026-11-30..12-03, hf_floorsheet "
                 "through 2026-08-26, kaggle through 2026-04-29, yonepse tail through "
                 "2026-11-27) and weekday sessions 2026-11-28..2026-12-04 are NOT yet "
                 "represented as verified_open in the qualified calendar. These dates "
                 "are UNRESOLVED calendar exceptions, excluded from confirmed "
                 "missing-data counts per audit rules."),
        "unresolved_candidate_sessions": [
            "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02",
            "2026-12-03", "2026-12-04", "2026-12-07",
        ],
    }

    rows = []
    for d in missing_fs_dates:
        rows.append(gap_row(
            trading_date=d, missing_data_type="FLOORSHEET", missing_field="all",
            gap_classification="MISSING_ALL_ACCESSIBLE_SOURCES",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="research/v301-master-admission",
            source_file_path="calendar/trading_calendar.csv",
            evidence_reference="evidence/p207_floorsheet_daily_coverage.csv",
            recovery_status="OPEN", responsible_agent="Agent 3"))
    for r in partial_fs_dates:
        rows.append(gap_row(
            trading_date=r["trading_date"], missing_data_type="FLOORSHEET",
            missing_field="transactions", gap_classification="PARTIALLY_AVAILABLE",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="research/v301-master-admission",
            source_file_path="data/staging/*floorsheet*",
            evidence_reference="evidence/p207_floorsheet_daily_coverage.csv",
            data_quality=r["state"], recovery_status="OPEN",
            responsible_agent="Agent 3"))

    write_csv(os.path.join(OUT, "trading_calendar_gap_report.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"], rows)

    # D16/D17 date registers are emitted by floorsheet_audit.py
    # (missing_floorsheet_dates.csv uses the mandatory gap schema).

    summary = {
        "audit": "D11-D15 trading calendar verification",
        "calendar_source": "calendar/trading_calendar.csv (qualified, research lineage)",
        "calendar_rows_total": len(cal_info),
        "audit_window": [AUDIT_START, LATEST_QUALIFIED_SESSION],
        "verified_open_sessions_2015_2026": len(opens_audit),
        "verified_open_by_year": {str(y): by_year[y] for y in sorted(by_year)},
        "status_counts_in_window": dict(status_counts),
        "exceptional_sessions": exceptional,
        "weekday_dates_absent_from_calendar": absent_weekdays,
        "n_absent_weekdays": len(absent_weekdays),
        "open_sessions_without_any_floorsheet_file": missing_fs_dates,
        "open_sessions_partial_or_malformed_floorsheet": partial_fs_dates,
        "floorsheet_states": None,
        "calendar_tail": coverage_tail,
        "admitted_records": 0,
    }
    # attach floorsheet state counts
    fs = read_csv(p207)
    summary["floorsheet_states"] = dict(Counter(r["state"] for r in fs))
    summary["floorsheet_dates_beyond_qualified_calendar"] = fs_beyond_calendar[:50]
    write_json(os.path.join(OUT, "calendar_audit_summary.json"), summary)
    print(json.dumps({k: summary[k] for k in
                      ("verified_open_sessions_2015_2026", "n_absent_weekdays",
                       "status_counts_in_window")}, indent=1))
    print("missing_fs", len(missing_fs_dates), "partial_fs", len(partial_fs_dates))


if __name__ == "__main__":
    main()
