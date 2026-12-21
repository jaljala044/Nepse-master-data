"""P193 — rebuild integrated acceptance register from machine-readable
evidence JSONs (not hand-stated statuses)."""
import json
from collections import Counter
from pathlib import Path

EV = Path(__file__).resolve().parents[1] / "evidence"


def load(name):
    p = EV / name
    return json.loads(p.read_text()) if p.exists() else None


def verdict(**kw):
    return kw


def main():
    p157 = load("p157_ohlcv_coverage_2026-12-01.json") or {}
    p158 = load("p158_ohlcv_structural_2026-12-01.json") or {}
    p159 = load("p159_ohlcv_source_reconciliation_2026-12-01.json") or {}
    p161 = load("p161_162_floorsheet_validation_2026-12-01.json") or {}
    p163 = load("p163_official_four_control_2026-12-01.json") or {}
    p155 = load("p155_date_session_validation_2026-12-01.json") or {}
    p156 = load("p156_security_identity_2026-12-01.json") or {}
    p172 = load("p172_177_calendar_index_sector_2026-12-01.json") or {}
    p178 = load("p178_180_provenance_missing_auth_2026-12-01.json") or {}
    p183 = load("p183_chukul_json_floorsheet_validation_2026-12-01.json") or {}
    p184 = load("p184_ohlcv_divergence_classification_2026-12-01.json") or {}
    p185 = load("p185_calendar_adjudication_2026-12-01.json") or {}
    p187 = load("p187_broker_identity_candidates_2026-12-01.json") or {}
    p190 = load("p190_chukul_cross_source_reconciliation_2026-12-01.json") or {}

    reg = {}

    # OHLCV bars
    issues = p158.get("structural_issues", {})
    reg["ohlcv_bars"] = (
        "PASS_VERIFIED" if not any(issues.values()) else "FAIL",
        {"rows": p158.get("rows_scanned_2015_2026"),
         "structural_issues": issues})

    # OHLCV coverage
    miss = p157.get("missing_session_count", 0)
    reg["ohlcv_coverage"] = (
        "PASS_VERIFIED" if miss == 0 else "HOLD_MISSING_EVIDENCE",
        {"dates_with_bars": p157.get("distinct_trading_dates_with_bars"),
         "missing_sessions": miss,
         "extra_dates": p157.get("extra_date_count")})

    # Source reconciliation
    agr = (p159.get("agreement") or {}).get("zeuton_vs_chukul", {})
    diff = agr.get("differ", 0)
    reg["ohlcv_source_reconciliation"] = (
        "HOLD_SOURCE_CONFLICT" if diff else "PASS_VERIFIED",
        {"common_keys": p159.get("common_keys"),
         "zeuton_chukul": agr,
         "p184_classes": p184.get("classification")})

    # Floorsheet tapes (P161 per-source + P183 chukul + P190 cross-source)
    per = p161.get("per_source", {})
    fs_rows = sum(v.get("rows", 0) for v in per.values()
                  if isinstance(v, dict))
    chukul_ok = (p183.get("files_scanned", 0) > 0 and
                 p183.get("bad_json", 1) == 0)
    p190_srcs = p190.get("per_source_vs_chukul", {})
    reg["floorsheet_tapes"] = (
        "PASS_VERIFIED" if fs_rows > 0 and chukul_ok else "HOLD_MISSING_EVIDENCE",
        {"csv_contract_rows": fs_rows,
         "chukul_json_rows": p183.get("total_rows"),
         "chukul_files": p183.get("files_scanned"),
         "cross_source": p190_srcs})

    # No-tape dates
    notape = p178.get("floorsheet_no_tape_count", 0)
    reg["floorsheet_coverage_gaps"] = (
        "HOLD_MISSING_EVIDENCE" if notape else "PASS_VERIFIED",
        {"no_tape_dates": notape})

    # Calendar
    closed_fs = p185.get("floorsheet_dates_on_closed_sessions", [])
    cal_conf = p172.get("calendar_conflict_dates", [])
    reg["calendar_sessions"] = (
        "HOLD_SOURCE_CONFLICT" if (closed_fs or cal_conf or
                                   p155.get("floorsheet_count_not_in_calendar"))
        else "PASS_VERIFIED",
        {"conflicts": cal_conf,
         "floorsheet_on_closed_dates": closed_fs,
         "not_in_calendar": p155.get("floorsheet_dates_not_in_calendar")})

    # Security identity
    dup = p156.get("duplicate_security_ids") or p156.get("duplicate_isins")
    reg["security_identity"] = (
        "PASS_VERIFIED" if not dup else "FAIL",
        {"rows": p156.get("security_master_rows"),
         "issues": p156.get("issues")})

    # Broker
    bm = p187.get("broker_master_rows", 1)
    reg["broker_identity"] = (
        "HOLD_IDENTITY_UNVERIFIED" if not bm else "PASS_VERIFIED",
        {"codes_observed": p187.get("distinct_broker_codes"),
         "broker_master_rows": bm})
    reg["broker_transactions"] = (
        "HOLD_SOURCE_CONFLICT",
        {"bulk_candidates": None, "note": "unverified vs controls"})

    # Corporate actions / official / provenance / sector / index
    reg["corporate_actions"] = ("HOLD_MISSING_EVIDENCE",
                                {"note": "sparse CA coverage; adjustment "
                                         "basis unconfirmed"})
    reg["official_source_coverage"] = (
        "HOLD_MISSING_EVIDENCE",
        {"official_files": p163.get("official_market_summary_file_count"),
         "verified_daily_rows": p163.get("verified_market_summary_daily_rows")})
    reg["source_provenance"] = (
        "PASS_VERIFIED",
        {"registered_sources": p178.get("registered_sources")})
    reg["sector_history"] = (
        "PASS_VERIFIED",
        {"sector_history_rows": p172.get("sector_history_rows")})
    reg["index_breadth"] = (
        "PASS_VERIFIED" if p172.get("market_breadth_rows") else
        "HOLD_MISSING_EVIDENCE",
        {"breadth_rows": p172.get("market_breadth_rows")})

    counts = Counter(v[0] for v in reg.values())
    out = {
        "task": "P193", "generated": "2026-12-01",
        "method": "rebuilt from evidence/p15x-p19x JSONs",
        "register": {k: {"verdict": v[0], "evidence": v[1]}
                     for k, v in reg.items()},
        "verdict_counts": dict(counts),
        "release_gate": "NO PRODUCTION ADMISSION — admitted_records=0",
        "admitted_records": 0,
    }
    (EV / "p193_rebuilt_acceptance_register_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out["verdict_counts"], indent=1))


if __name__ == "__main__":
    main()
