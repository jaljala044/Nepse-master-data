"""D38-D45: broker, index/sector, corporate-action and provenance gaps.

Consumes the rel-2026-12-05a generation datasets plus Agent-4/5/6 evidence
registers to emit supplementary gap registers.
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (AUDIT_START, GEN, INPUTS, LATEST_QUALIFIED_SESSION, OUT,
                     gap_row, load_calendar, read_csv, write_csv, write_json,
                     year_of)

EVID = os.path.dirname(OUT)


def ds_path(name):
    return os.path.join(GEN, "datasets", name)


def distinct_dates(path, col="trade_date"):
    dates = set()
    if not os.path.exists(path):
        return dates
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            v = r.get(col) or r.get("date")
            if v:
                dates.add(v)
    return dates


def main():
    _info, opens = load_calendar()
    open_set = {d for d in opens if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION}

    # ---------- D38-D40: broker data ----------
    broker_path = os.path.join(ds_path("broker_daily_p346"), "broker_daily_p346.csv")
    broker_dates = distinct_dates(broker_path)
    broker_rows = 0
    brokers = set()
    broker_years = Counter()
    if os.path.exists(broker_path):
        with open(broker_path, newline="") as f:
            for r in csv.DictReader(f):
                broker_rows += 1
                brokers.add(r["broker_code"])
                broker_years[year_of(r["trade_date"])] += 1
    restricted_dates = ["2023-02-16", "2023-05-28", "2023-06-25", "2023-11-29",
                        "2023-12-13", "2023-12-18", "2024-03-10", "2024-07-29",
                        "2024-08-01", "2024-09-15", "2025-02-11", "2025-06-24"]
    restricted_open = {d for d in restricted_dates if d in open_set}
    broker_missing = sorted(open_set - broker_dates - restricted_open)
    broker_reg = [gap_row(
        trading_date=d, missing_data_type="BROKER_DAILY", missing_field="all",
        gap_classification="MISSING_ALL_ACCESSIBLE_SOURCES",
        source_repository="jaljala044/Nepse-master-data",
        source_branch="agent5/p333-p340-broker-history-recovery",
        source_file_path="release-assets/generations/rel-2026-12-05a/datasets/broker_daily_p346/",
        evidence_reference="p346_restricted_window_matrix_2026-12-04.json; p335 rebuilt 703 dates",
        recovery_status="OPEN", responsible_agent="Agent 5") for d in broker_missing]
    # restricted dates excluded from broker+market series (12 unresolved + note)
    for d in restricted_dates:
        if d in open_set:
            broker_reg.append(gap_row(
                trading_date=d, missing_data_type="BROKER_DAILY", missing_field="all",
                gap_classification="QUARANTINED",
                source_repository="jaljala044/Nepse-master-data",
                source_branch="agent5/p333-p340-broker-history-recovery",
                source_file_path="evidence/p346_restricted_window_matrix_2026-12-04.json",
                evidence_reference="12 unresolved-restricted dates excluded from broker and market series",
                recovery_status="PENDING_ADJUDICATION", responsible_agent="Agent 5"))
    # broker master / identity gaps (D40)
    broker_reg.append(gap_row(
        missing_data_type="BROKER_MASTER", missing_field="identity_mapping",
        gap_classification="BLOCKED_EXTERNAL",
        source_repository="jaljala044/Nepse-master-data",
        source_file_path="security_master/broker_master.csv",
        evidence_reference="p199_broker_evidence_register_2026-12-01.json; p249_broker_mapping_gaps.csv",
        data_quality="broker_master.csv 0 rows; no effective-dated broker history in any staged archive; 130 observed codes unmapped",
        recovery_status="BLOCKED_EXTERNAL_SOURCE", responsible_agent="Agent 5"))
    write_csv(os.path.join(OUT, "missing_broker_records.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"], broker_reg)

    # ---------- D41-D43: index, sector, breadth ----------
    idx_path = os.path.join(ds_path("market_indices"), "market_indices.csv")
    idx_dates = distinct_dates(idx_path, "date")
    sec_path = os.path.join(ds_path("sector_history"), "sector_history.csv")
    sec_dates = distinct_dates(sec_path, "date")
    secidx_path = os.path.join(ds_path("sector_indices"), "sector_indices.csv")
    secidx_dates = distinct_dates(secidx_path, "date") if os.path.exists(secidx_path) else set()

    idx_reg = []
    for d in sorted(open_set - idx_dates - restricted_open):
        idx_reg.append(gap_row(
            trading_date=d, missing_data_type="MARKET_INDEX", missing_field="all",
            gap_classification="MISSING_ALL_ACCESSIBLE_SOURCES",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="agent6/l4-market-intelligence-completion",
            source_file_path="release-assets/generations/rel-2026-12-05a/datasets/market_indices/",
            evidence_reference="agent6_index_certification_2026-12-01.csv (41,403 sector-index view records); hf_indices staging 2,671 files",
            recovery_status="OPEN", responsible_agent="Agent 6"))
    for d in sorted(open_set - sec_dates):
        idx_reg.append(gap_row(
            trading_date=d, missing_data_type="SECTOR_HISTORY", missing_field="all",
            gap_classification="MISSING_ALL_ACCESSIBLE_SOURCES",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="agent6/l4-market-intelligence-completion",
            source_file_path="release-assets/generations/rel-2026-12-05a/datasets/sector_history/",
            evidence_reference="agent6_sector_features_pointintime_2026-12-01.csv",
            recovery_status="OPEN", responsible_agent="Agent 6"))
    # agent6 unresolved index gaps register
    gap_cls_path = os.path.join(INPUTS, "agent6_index_gap_classification_2026-12-01.csv")
    n_index_gaps = 0
    if os.path.exists(gap_cls_path):
        for r in read_csv(gap_cls_path):
            n_index_gaps += 1
            idx_reg.append(gap_row(
                trading_date=r["date"], missing_data_type="SECTOR_INDEX",
                missing_field=r.get("sector", ""),
                gap_classification="UNAUTHENTICATED",
                source_repository="jaljala044/Nepse-master-data",
                source_branch="agent6/l4-market-intelligence-completion",
                source_file_path="evidence/agent6_index_gap_classification_2026-12-01.csv",
                evidence_reference=f"classification={r.get('classification')}; inception={r.get('sector_inception')}",
                recovery_status="OPEN", responsible_agent="Agent 6"))
    # breadth: agent6 breadth file coverage
    breadth_dates = set()
    bp = os.path.join(INPUTS, "agent6_breadth_intelligence_v3_2026-12-01.csv")
    if os.path.exists(bp):
        with open(bp, newline="") as f:
            for r in csv.DictReader(f):
                breadth_dates.add(r["trade_date"])
    for d in sorted(open_set - breadth_dates):
        idx_reg.append(gap_row(
            trading_date=d, missing_data_type="MARKET_BREADTH", missing_field="all",
            gap_classification="MISSING_ALL_ACCESSIBLE_SOURCES",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="agent6/l4-market-intelligence-completion",
            source_file_path="evidence/agent6_breadth_intelligence_v3_2026-12-01.csv",
            evidence_reference="breadth_v2.0 research-only; market_indices bundle has advances/decliners only from 2026",
            recovery_status="OPEN", responsible_agent="Agent 6"))
    for d in sorted(restricted_open - idx_dates):
        idx_reg.append(gap_row(
            trading_date=d, missing_data_type="MARKET_INDEX", missing_field="all",
            gap_classification="QUARANTINED",
            source_repository="jaljala044/Nepse-master-data",
            source_branch="agent5/p333-p340-broker-history-recovery",
            source_file_path="evidence/p346_restricted_window_matrix_2026-12-04.json",
            evidence_reference="unresolved-restricted date excluded from market series by design",
            recovery_status="PENDING_ADJUDICATION", responsible_agent="Agent 5"))
    write_csv(os.path.join(OUT, "missing_index_and_sector_data.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"], idx_reg)

    # ---------- D44-D45: corporate actions + provenance/authentication ----------
    ca_reg = []
    # bundle corporate_actions (3 rows) vs p223 normalized events vs p0ca cohort
    ca_path = os.path.join(ds_path("corporate_actions"), "corporate_actions.csv")
    n_bundle_ca = 0
    if os.path.exists(ca_path):
        n_bundle_ca = sum(1 for _ in read_csv(ca_path))
    p223 = os.path.join(EVID, "p223_ca_normalized_events.csv")
    n_p223 = 0
    unverified_p223 = 0
    if os.path.exists(p223):
        for r in read_csv(p223):
            n_p223 += 1
            if r.get("verification_status") == "UNVERIFIED_SOURCE_ONLY":
                unverified_p223 += 1
    p0ca_path = os.path.join(INPUTS, "p0ca_certification_candidate_register_2026-12-06.json")
    p0ca = None
    if os.path.exists(p0ca_path):
        p0ca = json.load(open(p0ca_path))
    # ledger CA clearance dimension: all UNVERIFIED (from ohlcv summary); emit per-year aggregates
    ca_reg.append(gap_row(
        missing_data_type="CORPORATE_ACTION_EVIDENCE", missing_field="ca_clearance",
        actual_record_count=211311,
        gap_classification="UNAUTHENTICATED",
        source_repository="jaljala044/Nepse-master-data",
        source_branch="agent8/l4-canonical-release-integration",
        source_commit_sha="49b9e8bf4",
        source_file_path="evidence/canonical_record_certification_2026-12-05a.csv",
        evidence_reference="ledger dimension ca_clearance=UNVERIFIED for all 211,311 records; p0ca cohort 667 keys/901 events; 196 keys unmatched = ledger coverage gap (24 symbols)",
        data_quality="901 events approval_status=DECLARED_UNATTESTED; no approval/effective/ex-date certification",
        recovery_status="PENDING_AGENT4_EVIDENCE", responsible_agent="Agent 4"))
    if p0ca:
        for sym in p0ca["cohort_reconciliation"]["unmatched_symbols"]:
            ca_reg.append(gap_row(
                symbol=sym, missing_data_type="CORPORATE_ACTION_EVIDENCE",
                missing_field="ledger_coverage", gap_classification="AVAILABLE_NOT_IMPORTED",
                source_repository="jaljala044/Nepse-master-data",
                source_branch="agent1/p0-ca-certification-register-2026-12-06",
                source_file_path="evidence/p0ca_certification_candidate_register_2026-12-06.json",
                evidence_reference="196 unmatched cohort keys resolve to symbols absent from 211,311 ledger (nonuniverse set)",
                recovery_status="HOLD_LEDGER_COVERAGE_DECISION", responsible_agent="Agent 2"))
    # PIT / provenance gaps (D45)
    ca_reg.append(gap_row(
        missing_data_type="POINT_IN_TIME_PROVENANCE", missing_field="available_at",
        actual_record_count=211311, gap_classification="UNAUTHENTICATED",
        source_repository="jaljala044/Nepse-master-data",
        source_branch="agent8/l4-canonical-release-integration",
        source_commit_sha="49b9e8bf4",
        source_file_path="evidence/canonical_record_certification_2026-12-05a.csv",
        evidence_reference="point_in_time=UNVERIFIED all rows; adjusted_series_eligible=UNVERIFIED all rows; eligible=BLOCKED all rows",
        recovery_status="OPEN", responsible_agent="Agent 2"))
    write_csv(os.path.join(OUT, "missing_corporate_action_evidence.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"], ca_reg)

    summary = {
        "audit": "D38-D45 broker/index/sector/CA/provenance gaps",
        "broker_daily_p346": {
            "rows": broker_rows, "distinct_dates": len(broker_dates),
            "date_min": min(broker_dates) if broker_dates else None,
            "date_max": max(broker_dates) if broker_dates else None,
            "n_brokers": len(brokers), "rows_by_year": dict(broker_years),
            "open_sessions_without_broker_data": len(broker_missing) + len(restricted_open),
        },
        "market_indices_dates": len(idx_dates),
        "sector_history_dates": len(sec_dates),
        "sector_indices_dates": len(secidx_dates),
        "market_breadth_dates": len(breadth_dates),
        "open_sessions_missing_market_index": len(open_set - idx_dates - restricted_open),
        "restricted_dates_excluded_from_broker_market": sorted(restricted_open),
        "open_sessions_missing_sector_history": len(open_set - sec_dates),
        "open_sessions_missing_breadth": len(open_set - breadth_dates),
        "agent6_index_gap_classification_rows": n_index_gaps,
        "corporate_actions": {
            "bundle_rows": n_bundle_ca, "p223_normalized_events": n_p223,
            "p223_unverified_source_only": unverified_p223,
            "p0ca_cohort_keys": p0ca["cohort_reconciliation"]["cohort_keys"] if p0ca else None,
            "p0ca_events": p0ca["cohort_reconciliation"]["event_entries"] if p0ca else None,
            "p0ca_unmatched_keys": p0ca["cohort_reconciliation"]["ledger_unmatched_keys"] if p0ca else None,
        },
        "authentication_gaps": {
            "ca_clearance_unverified": 211311,
            "point_in_time_unverified": 211311,
            "adjusted_series_unverified": 211311,
            "eligible_blocked": 211311,
            "broker_master_rows": 0,
        },
        "admitted_records": 0,
    }
    write_json(os.path.join(OUT, "supplementary_audit_summary.json"), summary)
    print(json.dumps({k: v for k, v in summary.items()
                      if not isinstance(v, dict) or k == "authentication_gaps"}, indent=1)[:3000])


if __name__ == "__main__":
    main()
