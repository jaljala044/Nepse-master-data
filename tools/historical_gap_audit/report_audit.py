"""D46-D49: consolidated audit, coverage matrices, recovery backlog, master JSON.

Reads all registers produced by the sibling audit scripts and emits:
- historical_coverage_by_year.csv / historical_coverage_by_date.csv
- consolidated_data_recovery_backlog.csv
- historical_data_gap_audit.json (master summary)
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (AUDIT_START, LATEST_QUALIFIED_SESSION, OUT, TODAY,
                     gap_row, load_calendar, read_csv, write_csv, write_json,
                     year_of)

EVID = os.path.dirname(OUT)


def rows_of(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def main():
    cal_info, opens = load_calendar()
    open_by_year = Counter(year_of(d) for d in opens if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION)
    years = list(range(2015, 2027))

    # floorsheet daily states per year
    p207 = {r["date"]: r for r in read_csv(os.path.join(EVID, "p207_floorsheet_daily_coverage.csv"))}
    fs_ok_year = Counter()
    fs_inc_year = Counter()
    fs_miss_year = Counter()
    for d, r in p207.items():
        if not (AUDIT_START <= d <= LATEST_QUALIFIED_SESSION):
            continue
        if r["calendar_status"] not in ("verified_open", "verified_exceptional_open",
                                        "project_accepted_open"):
            continue
        y = year_of(d)
        if r["state"] == "VERIFIED_OPEN_WITH_TRANSACTIONS":
            fs_ok_year[y] += 1
        elif r["state"] == "FILE_PRESENT_VALID":
            pass  # valid file, zero trades - not a gap
        else:
            fs_inc_year[y] += 1
            fs_miss_year[y] += 1  # no usable transaction data

    # canonical OHLCV distinct dates per year (from certification ledger trade_dates;
    # canonical OHLCV extracts are 1:1 with ledger records)
    ledger_dates_year = defaultdict(set)
    with open("/Volumes/Untitled 2/NEPSE/Temp/devin_audit_inputs/canonical_record_certification_2026-12-05a.csv", newline="") as f:
        for r in csv.DictReader(f):
            ledger_dates_year[year_of(r["trade_date"])].add(r["trade_date"])
    canon_dates_year = Counter({y: len(s) for y, s in ledger_dates_year.items()})
    all_ledger_dates = set().union(*ledger_dates_year.values()) if ledger_dates_year else set()

    # turnover missing per year/classification
    t_missing_year = Counter()
    t_class_year = defaultdict(Counter)
    for r in rows_of("missing_turnover_records.csv"):
        y = year_of(r["trading_date"]) if r["trading_date"] else 0
        t_missing_year[y] += 1
        t_class_year[y][r["gap_classification"]] += 1

    # broker/index/sector/breadth missing per year
    broker_miss_year = Counter()
    for r in rows_of("missing_broker_records.csv"):
        if r["trading_date"]:
            broker_miss_year[year_of(r["trading_date"])] += 1
    idx_miss_year = Counter()
    for r in rows_of("missing_index_and_sector_data.csv"):
        if r["trading_date"]:
            idx_miss_year[year_of(r["trading_date"])] += 1

    # sector vs index vs breadth breakdown
    sec_miss_year = Counter()
    mkt_idx_miss_year = Counter()
    for r in rows_of("missing_index_and_sector_data.csv"):
        if r["trading_date"] and r["missing_data_type"] == "SECTOR_HISTORY":
            sec_miss_year[year_of(r["trading_date"])] += 1
        elif r["trading_date"] and r["missing_data_type"] == "MARKET_INDEX":
            mkt_idx_miss_year[year_of(r["trading_date"])] += 1

    # OHLCV register per year/classification
    ohlcv_class_year = defaultdict(Counter)
    for r in rows_of("missing_ohlcv_records.csv"):
        y = year_of(r["trading_date"]) if r["trading_date"] else 0
        ohlcv_class_year[y][r["gap_classification"]] += 1

    # CA/authentication: all 211,311 ledger rows UNVERIFIED -> per year from ledger
    ca_unverified_year = Counter()
    with open("/Volumes/Untitled 2/NEPSE/Temp/devin_audit_inputs/canonical_record_certification_2026-12-05a.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["ca_clearance"] != "VERIFIED":
                ca_unverified_year[year_of(r["trade_date"])] += 1

    yearly = []
    for y in years:
        sessions = open_by_year.get(y, 0)
        fs_ok = fs_ok_year.get(y, 0)
        fs_inc = fs_inc_year.get(y, 0)
        ohlcv_dates = canon_dates_year.get(y, 0)
        t_miss = t_missing_year.get(y, 0)
        t_avail = t_class_year.get(y, {}).get("AVAILABLE_NOT_IMPORTED", 0)
        t_unavail = t_class_year.get(y, {}).get("MISSING_ALL_ACCESSIBLE_SOURCES", 0)
        t_unres = sum(t_class_year.get(y, {}).get(c, 0)
                      for c in ("PARTIALLY_AVAILABLE", "SOURCE_CONFLICT",
                                "QUARANTINED", "UNAUTHENTICATED", "CORRUPTED"))
        b_miss = broker_miss_year.get(y, 0)
        i_miss = mkt_idx_miss_year.get(y, 0)
        s_miss = sec_miss_year.get(y, 0)
        o_avail = ohlcv_class_year.get(y, {}).get("AVAILABLE_NOT_IMPORTED", 0)
        o_unavail = ohlcv_class_year.get(y, {}).get("MISSING_ALL_ACCESSIBLE_SOURCES", 0)
        o_unres = sum(ohlcv_class_year.get(y, {}).get(c, 0)
                      for c in ("PARTIALLY_AVAILABLE", "SOURCE_CONFLICT",
                                "QUARANTINED", "UNAUTHENTICATED", "CORRUPTED"))
        ca_gap = ca_unverified_year.get(y, 0)
        # evidence coverage %: verified-open sessions with transaction floorsheet / verified opens
        ev_pct = round(100.0 * fs_ok / sessions, 2) if sessions else ""
        yearly.append({
            "year": y,
            "verified_trading_sessions": sessions,
            "floorsheet_dates_with_transactions": fs_ok,
            "floorsheet_dates_incomplete_or_missing": fs_inc,
            "canonical_ohlcv_dates": ohlcv_dates,
            "canonical_ohlcv_dates_missing": max(0, sessions - ohlcv_dates) if y <= 2026 else "",
            "missing_turnover_records": t_miss,
            "missing_broker_dates": b_miss,
            "missing_market_index_dates": i_miss,
            "missing_sector_dates": s_miss,
            "corporate_action_evidence_gaps": ca_gap,
            "authentication_gaps_unverified": ca_gap,
            "recoverable_records_available_not_imported": t_avail + o_avail,
            "confirmed_unavailable_records": t_unavail + o_unavail,
            "unresolved_records": t_unres + o_unres,
            "evidence_coverage_pct_floorsheet_sessions": ev_pct,
        })
    write_csv(os.path.join(OUT, "historical_coverage_by_year.csv"),
              list(yearly[0].keys()), yearly)

    # ---------- coverage by date ----------
    # one row per verified open session: floorsheet state, canonical ohlcv presence,
    # broker/index/sector/breadth presence
    # broker/index/sector/breadth presence sets
    broker_dates = set()
    bpath = "/Volumes/Untitled 2/NEPSE/release-assets/generations/rel-2026-12-05a/datasets/broker_daily_p346/broker_daily_p346.csv"
    if os.path.exists(bpath):
        with open(bpath, newline="") as f:
            for r in csv.DictReader(f):
                broker_dates.add(r["trade_date"])
    for name, key in [("market_indices", "date"), ("sector_history", "date"),
                      ("sector_indices", "date")]:
        p = f"/Volumes/Untitled 2/NEPSE/release-assets/generations/rel-2026-12-05a/datasets/{name}/{name}.csv"
        ds = set()
        if os.path.exists(p):
            with open(p, newline="") as f:
                for r in csv.DictReader(f):
                    ds.add(r.get(key) or r.get("trade_date") or r.get("date"))
        globals()[f"{name}_dates"] = ds
    breadth_dates = set()
    bp = "/Volumes/Untitled 2/NEPSE/Temp/devin_audit_inputs/agent6_breadth_intelligence_v3_2026-12-01.csv"
    if os.path.exists(bp):
        with open(bp, newline="") as f:
            for r in csv.DictReader(f):
                breadth_dates.add(r["trade_date"])

    all_ledger_dates = set().union(*ledger_dates_year.values()) if ledger_dates_year else set()
    daily = []
    for d in sorted(d for d in opens if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION):
        r = p207.get(d, {})
        daily.append({
            "trading_date": d,
            "calendar_status": cal_info.get(d, ""),
            "weekday": __import__("datetime").date.fromisoformat(d).strftime("%a"),
            "floorsheet_state": r.get("state", "NO_COVERAGE_ROW"),
            "floorsheet_sources": r.get("sources", ""),
            "canonical_ohlcv_present": d in all_ledger_dates,
            "broker_daily_present": d in broker_dates,
            "market_index_present": d in market_indices_dates,
            "sector_history_present": d in sector_history_dates,
            "sector_index_present": d in sector_indices_dates,
            "breadth_present": d in breadth_dates,
        })
    write_csv(os.path.join(OUT, "historical_coverage_by_date.csv"),
              list(daily[0].keys()), daily)

    # ---------- D49: consolidated recovery backlog ----------
    backlog = [
        {"rank": 1, "cohort": "turnover_34362_multisource_exact_agreement",
         "records": 34362, "classification": "AVAILABLE_NOT_IMPORTED",
         "description": "SOURCE_TURNOVER_MISSING records with >=2 floorsheet sources Decimal-exact agreement (floorsheet_candidate populated)",
         "recovery_action": "Agent-8 adjudicate overlay candidates into successor generation turnover sidecar",
         "responsible_agent": "Agent 8", "depends_on": "agent3/p0-turnover-certification overlay sha256=4c5e84ec",
         "evidence": "missing_turnover_records.csv; turnover_evidence_overlay_2026-12-05a.csv"},
        {"rank": 2, "cohort": "dedup_research_bundle_177974",
         "records": 177974, "classification": "AVAILABLE_NOT_IMPORTED",
         "description": "Deduplicated research history (159,442 nonuniverse + 18,532 historydata-recovered) absent from 211,311 ledger; incl. 24 CA-unmatched symbols",
         "recovery_action": "Owner/Agent-8 ledger coverage decision for nonuniverse population; unblocks CA-196 cohort",
         "responsible_agent": "Agent 8", "depends_on": "owner decision",
         "evidence": "missing_ohlcv_records.csv; agent8_data001_data009_residual_closure_2026-12-07.json"},
        {"rank": 3, "cohort": "ohlcv_dates_160_not_in_canonical",
         "records": 160, "classification": "AVAILABLE_NOT_IMPORTED",
         "description": "Verified-open sessions with zero canonical OHLCV (150 dedup-covered incl. Thu-dominant 2024-03..2026-06 pattern; 9 srijan-only)",
         "recovery_action": "Agent-7/Agent-8 import decision for research-covered sessions; investigate Thursday systematic gap",
         "responsible_agent": "Agent 7", "depends_on": "rank 2 ledger decision",
         "evidence": "ohlcv_turnover_audit_summary.json; missing_ohlcv_records.csv"},
        {"rank": 4, "cohort": "turnover_88560_single_source",
         "records": 88560, "classification": "PARTIALLY_AVAILABLE",
         "description": "SOURCE_TURNOVER_MISSING with exactly one floorsheet source (mostly kaggle-only pre-2023)",
         "recovery_action": "Agent-3 acquire second independent floorsheet source or Agent-8 single-source policy decision",
         "responsible_agent": "Agent 3", "depends_on": "external acquisition or policy",
         "evidence": "missing_turnover_records.csv"},
        {"rank": 5, "cohort": "floorsheet_incomplete_dates_83",
         "records": 83, "classification": "PARTIALLY_AVAILABLE",
         "description": "Verified-open sessions with partial/malformed floorsheet files (incl. 9 most-recent lone-yonepse dates 2026-11-17..27)",
         "recovery_action": "Agent-3 extend hf/chukul/yonepse coverage; re-ingest malformed files",
         "responsible_agent": "Agent 3", "depends_on": "none",
         "evidence": "missing_floorsheet_dates.csv; incomplete_floorsheet_transactions.csv"},
        {"rank": 6, "cohort": "turnover_1712_source_conflicts",
         "records": 1712, "classification": "SOURCE_CONFLICT",
         "description": "Multi-source floorsheet disagreement on missing turnover (1,434 chukul-vs-kaggle ~2023; 278 kaggle-vs-others 2024+)",
         "recovery_action": "Preserve conflicts; official NEPSE arbitration; known kaggle defects (HLBSL omission class)",
         "responsible_agent": "Agent 3", "depends_on": "official source",
         "evidence": "missing_turnover_records.csv; turnover_278_contract_diff.csv"},
        {"rank": 7, "cohort": "restricted_broker_market_12dates_636rows",
         "records": 636, "classification": "QUARANTINED",
         "description": "12 unresolved-restricted dates excluded from broker+market series; 636 floorsheet-reconstructed rows flagged agent5_broker_adjudication (2024-03-10, 2024-08-01)",
         "recovery_action": "Agent-5 adjudication; P346 propagation already excludes them fail-closed",
         "responsible_agent": "Agent 5", "depends_on": "none",
         "evidence": "missing_broker_records.csv; p346_restricted_window_matrix_2026-12-04.json"},
        {"rank": 8, "cohort": "market_index_history_2524_dates",
         "records": 2524, "classification": "MISSING_ALL_ACCESSIBLE_SOURCES",
         "description": "NEPSE index/market-summary daily series covers only 195 dates in bundle vs 2,719 sessions",
         "recovery_action": "Agent-6 extend index acquisition (hf_indices 2,671 files + sharesansar_index_history staged)",
         "responsible_agent": "Agent 6", "depends_on": "none",
         "evidence": "missing_index_and_sector_data.csv"},
        {"rank": 9, "cohort": "broker_daily_pre2023_and_tail",
         "records": 2016, "classification": "MISSING_ALL_ACCESSIBLE_SOURCES",
         "description": "broker_daily_p346 covers only 2023-01-01..2026-04-29 (703 dates, 92 brokers); no pre-2023 broker aggregates in any source",
         "recovery_action": "Agent-5 assess external NEPSE broker-wise archives; G04 tail gap-fill ongoing",
         "responsible_agent": "Agent 5", "depends_on": "external source",
         "evidence": "missing_broker_records.csv"},
        {"rank": 10, "cohort": "sector_history_52_dates",
         "records": 52, "classification": "MISSING_ALL_ACCESSIBLE_SOURCES",
         "description": "sector_history bundle misses 52 verified-open sessions",
         "recovery_action": "Agent-6 backfill from hf_indices staging",
         "responsible_agent": "Agent 6", "depends_on": "none",
         "evidence": "missing_index_and_sector_data.csv"},
        {"rank": 11, "cohort": "calendar_extension_post_20261127",
         "records": 8, "classification": "UNAUTHENTICATED",
         "description": "Qualified calendar ends 2026-11-27; physical data exists through ~2026-12-03 (G04 gap-fill) and weekdays to 2026-12-07 unverified",
         "recovery_action": "Agent-6 calendar extension adjudication for 2026-11-28..2026-12-07",
         "responsible_agent": "Agent 6", "depends_on": "session evidence",
         "evidence": "calendar_audit_summary.json"},
        {"rank": 12, "cohort": "turnover_3143_no_coverage",
         "records": 3143, "classification": "MISSING_ALL_ACCESSIBLE_SOURCES",
         "description": "SOURCE_TURNOVER_MISSING with zero floorsheet coverage in kaggle/hf/chukul indexes",
         "recovery_action": "Agent-3 external acquisition (official NEPSE turnover) or reconstruct from complete floorsheets",
         "responsible_agent": "Agent 3", "depends_on": "external source",
         "evidence": "missing_turnover_records.csv"},
        {"rank": 13, "cohort": "corporate_action_clearance_211311",
         "records": 211311, "classification": "UNAUTHENTICATED",
         "description": "ca_clearance=UNVERIFIED for every ledger record; 901 cohort events DECLARED_UNATTESTED; 196 keys ledger-unmatched",
         "recovery_action": "Agent-4 verified ex-date evidence; Agent-2 extended certification ledger",
         "responsible_agent": "Agent 4", "depends_on": "rank 2 for unmatched keys",
         "evidence": "missing_corporate_action_evidence.csv; p0ca register"},
        {"rank": 14, "cohort": "broker_master_identity",
         "records": 130, "classification": "BLOCKED_EXTERNAL",
         "description": "broker_master.csv empty; 130 observed broker codes lack identity/effective dates; NEPSE/CDSC member directory not on disk",
         "recovery_action": "Acquire official member directory (external); until then HOLD_IDENTITY_UNVERIFIED",
         "responsible_agent": "Agent 5", "depends_on": "external source",
         "evidence": "missing_broker_records.csv; p249_broker_mapping_gaps.csv"},
        {"rank": 15, "cohort": "calendar_unexplained_weekdays_7",
         "records": 7, "classification": "UNAUTHENTICATED",
         "description": "Sun-Thu dates absent from qualified calendar: 2015-02-19, 2015-04-27, 2015-04-28, 2017-06-29, 2018-06-05, 2020-05-14, 2021-03-08 (2 coincide with known chukul phantom dates)",
         "recovery_action": "Agent-6 adjudicate vs holiday evidence; phantom-bar filter already excludes 2015-02-19/2021-03-08",
         "responsible_agent": "Agent 6", "depends_on": "none",
         "evidence": "calendar_audit_summary.json"},
    ]
    write_csv(os.path.join(OUT, "consolidated_data_recovery_backlog.csv"),
              ["rank", "cohort", "records", "classification", "description",
               "recovery_action", "responsible_agent", "depends_on", "evidence"],
              backlog)

    # ---------- master JSON ----------
    master = {
        "artifact": "historical_data_gap_audit",
        "generated_for": "historical_gap_audit_2026-12-07",
        "generated_by": "Devin cross-repository audit",
        "admitted_records": 0,
        "production": "HOLD",
        "ai_buy": "DISABLED",
        "expenditure_usd": 0,
        "audit_window": {"start": AUDIT_START, "end": LATEST_QUALIFIED_SESSION,
                          "today": TODAY,
                          "note": "qualified calendar verified_open ends 2026-11-27; later dates unresolved"},
        "repositories": {
            "jaljala044/Nepse-master-data": {"default": "main", "audit_inputs": [
                "agent8/l4-canonical-release-integration@49b9e8bf4",
                "agent3/p0-turnover-certification@d1872f44c",
                "agent1/p0-ca-certification-register-2026-12-06",
                "research/v301-master-admission"]},
            "jaljala044/nepse-elite-ai-scanner-pro": {"default": "main",
                "note": "runtime repo; certification data consumed via master-data bundles"},
            "jaljala044/nepse-smc-data": {"default": "main",
                "note": "SMC/reference data; floorsheet parity audit branches present"},
            "jaljala044/nepse-history-starter": {"default": "main",
                "note": "historical price import tooling + reference exports"},
            "jaljala044/nepse-automation": {"status": "BLOCKED_EXTERNAL",
                "note": "API 404 - not accessible (private or nonexistent)"},
        },
        "reported_populations_reconciled": {
            "211311_blocked_certification_records": "canonical_record_certification_2026-12-05a.csv rows; all eligible=BLOCKED",
            "127777_SOURCE_TURNOVER_MISSING": "ledger turnover_evidence dimension; decomposed 34,362 AVAILABLE_NOT_IMPORTED / 88,560 PARTIALLY_AVAILABLE / 1,712 SOURCE_CONFLICT / 3,143 MISSING_ALL_ACCESSIBLE_SOURCES",
            "159442_hold_only_extension_observations": "nonuniverse_price_histories population in dedup bundle (77 symbols); RESEARCH_ONLY/HOLD pending ledger coverage decision",
            "177974_distinct_price_history_keys": "agent6_deduplicated_research_bundle rows (258 symbols, 2,715 dates); all absent from canonical ledger",
            "636_restricted_floorsheet_rows": "agent5_broker_adjudication flag on 2024-03-10 (304) + 2024-08-01 (332) in agent6_ohlcv_v2_reconstructed; VERIFIED by direct count",
        },
        "key_findings": [
            "0 verified-open sessions entirely missing floorsheet files; 83 sessions partial/malformed",
            "160 verified-open sessions lack canonical OHLCV; all have physical research coverage (150 dedup, 9 srijan-only, 1 overlap); systematic Thursday-dominant gap 2024-03..2026-06",
            "0 verified-open sessions missing all accessible OHLCV sources",
            "canonical OHLCV: 2,560 distinct dates, 0 null fields, 0 geometry violations, 0 duplicate keys (211,311 records)",
            "dedup bundle: 177,974 rows, 173,484 GEOMETRY_PASS / 4,490 GEOMETRY_FAIL",
            "market_indices bundle covers only 195/2,719 sessions; sector_history 2,671; breadth 2,719 (research-only)",
            "broker_daily covers 703 dates 2023-01-01..2026-04-29 only; broker_master empty (BLOCKED_EXTERNAL)",
            "12 unresolved-restricted dates excluded from broker+market series; 5 partial-rebuilt flagged",
            "7 Sun-Thu dates absent from qualified calendar (2 are known chukul phantom dates)",
            "ca_clearance/point_in_time/adjusted_series UNVERIFIED for all 211,311 records; eligible=0",
        ],
        "coverage_by_year_file": "historical_coverage_by_year.csv",
        "coverage_by_date_file": "historical_coverage_by_date.csv",
        "backlog_file": "consolidated_data_recovery_backlog.csv",
        "d_task_status": "see AUDIT_REPORT.md",
    }
    write_json(os.path.join(OUT, "historical_data_gap_audit.json"), master)
    write_json(os.path.join(OUT, "coverage_summary.json"),
               {"by_year": yearly})
    print("yearly rows:", len(yearly), "daily rows:", len(daily), "backlog:", len(backlog))


if __name__ == "__main__":
    main()
