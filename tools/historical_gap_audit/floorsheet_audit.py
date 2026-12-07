"""D16-D25: floorsheet completeness audit.

Aggregates existing verified registers (p207/p221 daily coverage, kaggle
coverage audit, p131 contract exception ledger, chukul coverage map,
HF coverage, Agent-3 floorsheet turnover indexes) into date-wise and
issue-level gap registers. No source files are modified.
"""
import json
import os
import sys
from collections import Counter, defaultdict
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (A3_WT, AUDIT_START, LATEST_QUALIFIED_SESSION, OUT,
                     gap_row, read_csv, write_csv, write_json, year_of)

EVID = os.path.join(os.path.dirname(OUT))
A3_FS = os.path.join(A3_WT, "evidence", "a3_p0_turnover")


def p207_states():
    rows = read_csv(os.path.join(EVID, "p207_floorsheet_daily_coverage.csv"))
    return {r["date"]: r for r in rows}


def main():
    states = p207_states()

    # ---------- D16/D17: missing vs incomplete floorsheet dates ----------
    missing_dates = []
    incomplete_dates = []
    for d, r in sorted(states.items()):
        if d < AUDIT_START or d > LATEST_QUALIFIED_SESSION:
            continue
        if r["calendar_status"] not in ("verified_open", "verified_exceptional_open",
                                        "project_accepted_open"):
            continue
        st = r["state"]
        if st == "VERIFIED_OPEN_WITH_TRANSACTIONS":
            continue
        rec = {"trading_date": d, "calendar_status": r["calendar_status"],
               "floorsheet_state": st, "sources": r["sources"],
               "rows_present": r["rows"],
               "evidence_reference": "evidence/p207_floorsheet_daily_coverage.csv",
               "responsible_agent": "Agent 3"}
        if st == "FILE_PRESENT_VALID":
            rec["gap_classification"] = "NOT_APPLICABLE"  # valid file, zero trades
            rec["note"] = "valid floorsheet file, zero transactions observed"
        elif st == "FILE_PRESENT_MALFORMED":
            rec["gap_classification"] = "CORRUPTED"
            incomplete_dates.append(rec)
        else:
            rec["gap_classification"] = "PARTIALLY_AVAILABLE"
            incomplete_dates.append(rec)
        if st != "FILE_PRESENT_VALID":
            missing_dates.append(rec)

    write_csv(os.path.join(OUT, "missing_floorsheet_dates.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"],
              [gap_row(
                  trading_date=r["trading_date"], missing_data_type="FLOORSHEET",
                  missing_field="transactions",
                  actual_record_count=r["rows_present"],
                  gap_classification=r["gap_classification"],
                  source_repository="jaljala044/Nepse-master-data",
                  source_branch="research/v301-master-admission",
                  source_file_path="data/staging/*floorsheet*",
                  evidence_reference="evidence/p207_floorsheet_daily_coverage.csv",
                  data_quality=f"state={r['floorsheet_state']}; sources={r['sources']}; rows={r['rows_present']}",
                  recovery_status="OPEN", responsible_agent="Agent 3")
               for r in missing_dates])

    # ---------- D18-D23: transaction-level issues ----------
    issues = []

    # p131 contract exception ledger aggregated per date+exception (kaggle lineage)
    p131 = os.path.join(EVID, "p131_contract_exception_ledger_2026-11-30", "exception_rows.csv")
    p131_by_date = defaultdict(Counter)
    p131_rows = 0
    if os.path.exists(p131):
        for r in read_csv(p131):
            p131_rows += 1
            p131_by_date[r["trade_date"]][r["exception"]] += 1
    for d, ctr in sorted(p131_by_date.items()):
        for exc, n in ctr.most_common():
            issues.append(gap_row(
                trading_date=d, missing_data_type="FLOORSHEET_TRANSACTIONS",
                missing_field=exc, actual_record_count=n,
                gap_classification="PARTIALLY_AVAILABLE",
                source_repository="jaljala044/Nepse-master-data",
                source_branch="research/v301-master-admission",
                source_file_path="data/staging/kaggle_floorsheet/NEPSE_data",
                evidence_reference="evidence/p131_contract_exception_ledger_2026-11-30/exception_rows.csv",
                data_quality=f"kaggle contract exception {exc}",
                recovery_status="REGISTERED", responsible_agent="Agent 3"))

    # kaggle vs rajeevpaudel date comparison defective classes
    kc = os.path.join(EVID, "kaggle_floorsheet_coverage_audit_2026-11-30", "date_comparison.csv")
    kaggle_defective = Counter()
    if os.path.exists(kc):
        for r in read_csv(kc):
            cls = r["class"]
            if cls in ("ROWS_UNDERCOUNT", "SYMBOLS_MISSING", "WRONG_CONTENT"):
                kaggle_defective[r["trade_date"]] += 1
                issues.append(gap_row(
                    trading_date=r["trade_date"], missing_data_type="FLOORSHEET_TRANSACTIONS",
                    missing_field=f"kaggle_vs_rp:{cls}",
                    actual_record_count=r.get("missing_equity_symbols") or r.get("kaggle_rows") or "",
                    gap_classification="PARTIALLY_AVAILABLE",
                    source_repository="jaljala044/Nepse-master-data",
                    source_branch="research/v301-master-admission",
                    source_file_path=r.get("kaggle_file", "data/staging/kaggle_floorsheet"),
                    evidence_reference="evidence/kaggle_floorsheet_coverage_audit_2026-11-30/date_comparison.csv",
                    data_quality=f"class={cls} row_ratio={r.get('row_ratio','')}",
                    recovery_status="REGISTERED", responsible_agent="Agent 3"))

    # corrupt chukul floorsheet file (truncated JSON, successor manifest evidence)
    issues.append(gap_row(
        trading_date="2025-07-27", missing_data_type="FLOORSHEET_TRANSACTIONS",
        missing_field="file_integrity", gap_classification="CORRUPTED",
        source_repository="jaljala044/Nepse-master-data",
        source_branch="agent8/l4-canonical-release-integration",
        source_file_path="data/staging/chukul_floorsheet/bydate/2025-07-27.json",
        evidence_reference="release-assets/generations/rel-2026-12-07a-data001-successor/successor_manifest.json",
        data_quality="JSON parse fails at char 24326144 (truncated); hf+kaggle cover date",
        recovery_status="ALTERNATE_CAPTURES_AVAILABLE", responsible_agent="Agent 3"))

    # chukul coverage map: sessions probed but empty/errors (none observed) + coverage span
    chukul_map = os.path.join(EVID, "chukul_floorsheet_coverage_map_2026-11-29.json")
    chukul_covered = set()
    if os.path.exists(chukul_map):
        d = json.load(open(chukul_map))
        chukul_covered = {e["date"] for e in d.get("covered_dates", [])}

    # 636 restricted floorsheet rows (Agent-5 p346 / Agent-6 flag) - D24
    issues.append(gap_row(
        trading_date="2024-03-10,2024-08-01", missing_data_type="FLOORSHEET_TRANSACTIONS",
        missing_field="broker_adjudication_flag", actual_record_count=636,
        gap_classification="QUARANTINED",
        source_repository="jaljala044/Nepse-master-data",
        source_branch="agent8/l4-canonical-release-integration",
        source_file_path="evidence/agent6_ohlcv_v2_reconstructed_2026-12-03.csv",
        evidence_reference="evidence/p346_restricted_window_matrix_2026-12-04.json; verified count=636 rows (304 on 2024-03-10, 332 on 2024-08-01)",
        data_quality="agent5_broker_adjudication flag; unresolved-restricted dates excluded from broker+market series",
        recovery_status="PENDING_AGENT5_ADJUDICATION", responsible_agent="Agent 5"))

    write_csv(os.path.join(OUT, "incomplete_floorsheet_transactions.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"], issues)

    # ---------- D21: cross-source daily totals from Agent-3 floorsheet indexes ----------
    src_daily = defaultdict(lambda: defaultdict(lambda: [0, Decimal("0")]))
    idx_files = {
        "kaggle": os.path.join(A3_FS, "floorsheet_index_kaggle.jsonl"),
        "hf": os.path.join(A3_FS, "floorsheet_index_hf.jsonl"),
        "chukul": os.path.join(A3_FS, "floorsheet_index_chukul.jsonl"),
    }
    idx_rows = Counter()
    for src, path in idx_files.items():
        if not os.path.exists(path):
            continue
        with open(path) as f:
            for line in f:
                r = json.loads(line)
                idx_rows[src] += 1
                cell = src_daily[r["trade_date"]][src]
                cell[0] += int(r["rows"])
                cell[1] += Decimal(r["turnover"])
    # per-date comparison rows where >=2 sources present
    totals_rows = []
    for d in sorted(src_daily):
        srcs = src_daily[d]
        if len(srcs) >= 2:
            vals = {s: (v[0], str(v[1])) for s, v in srcs.items()}
            # flag disagreement beyond tiny rounding
            turnovers = [Decimal(v[1]) for v in vals.values()]
            spread = max(turnovers) - min(turnovers) if turnovers else Decimal(0)
            agree = spread <= Decimal("1")
            totals_rows.append({
                "trading_date": d, "n_sources": len(srcs),
                "sources": "|".join(sorted(srcs)),
                "turnover_by_source": json.dumps(vals, sort_keys=True),
                "max_turnover_spread": str(spread),
                "sources_agree_within_1npr": agree,
                "gap_classification": "SOURCE_CONFLICT" if not agree else "",
                "evidence_reference": "md-a3-turnover-wt/evidence/a3_p0_turnover/floorsheet_index_*.jsonl",
                "responsible_agent": "Agent 3"})
    write_csv(os.path.join(OUT, "floorsheet_cross_source_daily_totals.csv"),
              ["trading_date", "n_sources", "sources", "turnover_by_source",
               "max_turnover_spread", "sources_agree_within_1npr",
               "gap_classification", "evidence_reference", "responsible_agent"],
              totals_rows)

    # ---------- D25: consolidated date-wise floorsheet gap register ----------
    # merge p207 missing/incomplete + corrupt + restricted into one register
    reg = []
    for r in missing_dates:
        reg.append({"trading_date": r["trading_date"],
                    "issue": r["floorsheet_state"],
                    "classification": r["gap_classification"],
                    "detail": f"sources={r['sources']} rows={r['rows_present']}"})
    reg.append({"trading_date": "2025-07-27", "issue": "CORRUPT_CHUKUL_JSON",
                "classification": "CORRUPTED",
                "detail": "truncated JSON char 24326144; hf+kaggle cover"})
    reg.append({"trading_date": "2024-03-10", "issue": "RESTRICTED_636_PART1",
                "classification": "QUARANTINED", "detail": "304 rows agent5_broker_adjudication"})
    reg.append({"trading_date": "2024-08-01", "issue": "RESTRICTED_636_PART2",
                "classification": "QUARANTINED", "detail": "332 rows agent5_broker_adjudication"})
    write_csv(os.path.join(OUT, "floorsheet_gap_register.csv"),
              ["trading_date", "issue", "classification", "detail"], reg)

    summary = {
        "audit": "D16-D25 floorsheet completeness",
        "open_sessions_with_transactions": sum(
            1 for d, r in states.items()
            if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION
            and r["calendar_status"] in ("verified_open", "verified_exceptional_open",
                                         "project_accepted_open")
            and r["state"] == "VERIFIED_OPEN_WITH_TRANSACTIONS"),
        "open_sessions_missing_floorsheet_entirely": [r["trading_date"] for r in missing_dates
                                                    if r["gap_classification"] == "MISSING_ALL_ACCESSIBLE_SOURCES"],
        "open_sessions_incomplete_or_corrupt": [
            {"date": r["trading_date"], "state": r["floorsheet_state"],
             "class": r["gap_classification"]} for r in missing_dates],
        "n_open_sessions_incomplete_or_corrupt": len(missing_dates),
        "p131_exception_rows": p131_rows,
        "p131_exception_dates": len(p131_by_date),
        "kaggle_defective_dates": len(kaggle_defective),
        "kaggle_defective_class_counts": dict(kaggle_defective),
        "restricted_636_rows": {"total": 636, "dates": {"2024-03-10": 304, "2024-08-01": 332},
                                "status": "VERIFIED by direct count on agent6_ohlcv_v2_reconstructed_2026-12-03.csv"},
        "floorsheet_index_rows": dict(idx_rows),
        "cross_source_date_conflicts": sum(1 for r in totals_rows if r["gap_classification"]),
        "admitted_records": 0,
    }
    summary["verified_open_sessions_with_floorsheet_in_window"] = summary["open_sessions_with_transactions"]
    write_json(os.path.join(OUT, "floorsheet_audit_summary.json"), summary)
    print(json.dumps({k: v for k, v in summary.items() if not isinstance(v, (list, dict))}, indent=1))
    print("missing_dates", len(missing_dates), "issues", len(issues), "conflict_dates", summary["cross_source_date_conflicts"])


if __name__ == "__main__":
    main()
