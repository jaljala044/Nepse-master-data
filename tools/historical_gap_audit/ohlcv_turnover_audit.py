"""D26-D37: OHLCV and turnover completeness audit.

Joins the canonical certification ledger (211,311 records), the Agent-3
turnover evidence overlay, the deduplicated research history bundle
(177,974 rows) and the canonical yearly OHLCV extracts to produce
record-level gap registers with honest classifications.
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hga_lib import (AUDIT_START, EVIDENCE, GEN, INPUTS, MD_REPO, NEPSE,
                     LATEST_QUALIFIED_SESSION, OUT, INPUT_PINS, gap_row,
                     load_calendar, read_csv, write_csv, write_json, year_of)

EVID = EVIDENCE
LEDGER = INPUT_PINS["canonical_ledger"]["local"]
OVERLAY = INPUT_PINS["turnover_overlay"]["local"]
DEDUP = INPUT_PINS["dedup_history"]["local"]
SIDECAR = INPUT_PINS["turnover_sidecar"]["local"]


def load_ledger():
    rows = []
    with open(LEDGER, newline="") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def load_overlay():
    idx = {}
    with open(OVERLAY, newline="") as f:
        for r in csv.DictReader(f):
            idx[(r["symbol"], r["trade_date"])] = r
    return idx


def canonical_ohlcv_stats():
    """Scan canonical yearly OHLCV CSVs: dates, nulls, geometry, dup keys."""
    cdir = os.path.join(GEN, "canonical")
    dates = set()
    nulls = Counter()
    geom_bad = []
    keys = Counter()
    n = 0
    per_year_rows = Counter()
    fields = ["open", "high", "low", "close", "volume"]
    for fn in sorted(os.listdir(cdir)):
        if not fn.endswith(".csv"):
            continue
        with open(os.path.join(cdir, fn), newline="") as f:
            for r in csv.DictReader(f):
                n += 1
                d = r["trade_date"]
                dates.add(d)
                per_year_rows[year_of(d)] += 1
                keys[(r["symbol"], d)] += 1
                vals = {}
                for k in fields:
                    v = r.get(k, "")
                    if v in ("", None):
                        nulls[k] += 1
                    else:
                        try:
                            vals[k] = Decimal(v)
                        except Exception:
                            nulls[k + "_nondecimal"] += 1
                if len(vals) == 5:
                    o, h, l, c, vol = (vals[k] for k in fields)
                    if h < l or c < l or c > h or o < 0 or h < 0 or l < 0 or vol < 0:
                        geom_bad.append({"symbol": r["symbol"], "trade_date": d,
                                         "open": str(o), "high": str(h), "low": str(l),
                                         "close": str(c), "volume": str(vol)})
    dups = {f"{s}|{d}": c for (s, d), c in keys.items() if c > 1}
    return {
        "rows": n, "distinct_dates": sorted(dates), "n_dates": len(dates),
        "null_counts": dict(nulls), "geometry_violations": geom_bad,
        "n_geometry_violations": len(geom_bad), "duplicate_keys": dups,
        "n_duplicate_keys": len(dups), "rows_by_year": dict(per_year_rows),
    }


def dedup_stats():
    """Dedup research bundle: populations, lifecycle, geometry, dates."""
    pop = Counter()
    geom = Counter()
    life = Counter()
    dates = set()
    symbols = set()
    per_year = Counter()
    lifecycle_dates = defaultdict(set)  # symbol -> dates (for lifecycle exclusion)
    all_dates = set()
    n = 0
    with open(DEDUP, newline="") as f:
        for r in csv.DictReader(f):
            n += 1
            pop[r.get("population", "")] += 1
            geom[r.get("geometry_status", "")] += 1
            life[r.get("lifecycle_status", "")] += 1
            d = r["trade_date"]
            dates.add(d)
            all_dates.add(d)
            symbols.add(r["symbol"])
            per_year[year_of(d)] += 1
            lifecycle_dates[r["symbol"]].add(d)
    return {"rows": n, "populations": dict(pop), "geometry": dict(geom),
            "lifecycle": dict(life), "n_dates": len(dates),
            "date_min": min(dates), "date_max": max(dates),
            "n_symbols": len(symbols), "rows_by_year": dict(per_year),
            "symbol_dates": lifecycle_dates, "all_dates": all_dates}


def turnover_classification(overlay_row):
    """Map overlay fields to the 7 required turnover dispositions."""
    srcs = [s for s in overlay_row["floorsheet_sources"].split(";") if s]
    cand = overlay_row["floorsheet_candidate"].strip()
    if not srcs:
        return "MISSING_ALL_ACCESSIBLE_SOURCES", "no floorsheet coverage in kaggle/hf/chukul indexes"
    if len(srcs) == 1:
        return "PARTIALLY_AVAILABLE", f"single-source floorsheet evidence ({srcs[0]}); not promoted per Agent-3 fail-closed rule"
    if cand:
        return "AVAILABLE_NOT_IMPORTED", f">=2 floorsheet sources exact-agree candidate={cand}; awaiting Agent-8 adjudication"
    return "SOURCE_CONFLICT", f"multi-source disagreement ({overlay_row['floorsheet_sources']}); {overlay_row['floorsheet_detail'][:80]}"


def main():
    ledger = load_ledger()
    overlay = load_overlay()
    can = canonical_ohlcv_stats()
    dd = dedup_stats()
    _cal_info, opens = load_calendar()
    open_set = {d for d in opens if AUDIT_START <= d <= LATEST_QUALIFIED_SESSION}

    # ---------- ledger dimension stats ----------
    dim = Counter()
    year_counts = Counter()
    missing_turnover_rows = []
    for r in ledger:
        for k in ("identity", "lifecycle", "session", "source_bytes",
                  "source_provenance", "price_basis", "ca_clearance",
                  "point_in_time", "admission_authority", "raw_price_eligible",
                  "raw_price_authenticated", "adjusted_series_eligible",
                  "turnover_evidence", "eligible"):
            dim[f"{k}={r[k]}"] += 1
        year_counts[year_of(r["trade_date"])] += 1
        if r["turnover_evidence"] == "SOURCE_TURNOVER_MISSING":
            ov = overlay.get((r["symbol"], r["trade_date"]), {})
            cls, detail = turnover_classification(ov) if ov else \
                ("UNAUTHENTICATED", "no overlay row")
            missing_turnover_rows.append(gap_row(
                trading_date=r["trade_date"], symbol=r["symbol"],
                security_id=r["security_id"], missing_data_type="TURNOVER",
                missing_field="turnover", gap_classification=cls,
                source_repository="jaljala044/Nepse-master-data",
                source_branch="agent8/l4-canonical-release-integration",
                source_commit_sha="49b9e8bf4",
                source_file_path="evidence/canonical_record_certification_2026-12-05a.csv",
                available_recovery_sources=ov.get("floorsheet_sources", ""),
                evidence_reference="agent3 turnover_evidence_overlay_2026-12-05a.csv sha256=4c5e84ec",
                data_quality=detail,
                recovery_status="OPEN", responsible_agent="Agent 3"))

    write_csv(os.path.join(OUT, "missing_turnover_records.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"],
              missing_turnover_rows)

    # ---------- D26-D31: OHLCV date/field gaps ----------
    canon_dates = set(can["distinct_dates"])
    canon_keys = {(r["symbol"], r["trade_date"]) for r in ledger}
    all_dedup_dates = dd["all_dates"]
    # srijan_nepse_data daily OHLCV coverage (staging, SECONDARY_MIRROR lineage)
    srijan_dates = set()
    srijan_root = os.path.join(MD_REPO, "data", "staging",
                               "srijan_nepse_data", "daily")
    if not os.path.isdir(srijan_root):
        srijan_root = os.path.join(NEPSE, "Nepse-master-data", "data",
                                   "staging", "srijan_nepse_data", "daily")
    if os.path.isdir(srijan_root):
        for yr in os.listdir(srijan_root):
            ydir = os.path.join(srijan_root, yr)
            if os.path.isdir(ydir):
                for fn in os.listdir(ydir):
                    if fn.endswith(".csv"):
                        srijan_dates.add(fn[:-4])
    ohlcv_rows = []
    # dates fully missing from canonical within qualified window
    for d in sorted(open_set - canon_dates):
        if d in all_dedup_dates:
            cls = "AVAILABLE_NOT_IMPORTED"
            rec = "agent6_deduplicated_history"
            dq = "physical research coverage exists in dedup bundle"
        elif d in srijan_dates:
            cls = "AVAILABLE_NOT_IMPORTED"
            rec = "data/staging/srijan_nepse_data/daily (SECONDARY_MIRROR, nepse_history_api lineage; single-source, weaker evidence)"
            dq = "only srijan_nepse_data daily file covers this verified open session; not in canonical or dedup bundle"
        else:
            cls = "MISSING_ALL_ACCESSIBLE_SOURCES"
            rec = ""
            dq = "no canonical, dedup or srijan coverage on verified open session"
        ohlcv_rows.append(gap_row(
            trading_date=d, missing_data_type="OHLCV", missing_field="all_fields",
            gap_classification=cls,
            source_repository="jaljala044/Nepse-master-data",
            source_branch="agent8/l4-canonical-release-integration",
            source_commit_sha="49b9e8bf4",
            source_file_path="release-assets/generations/rel-2026-12-05a/canonical/",
            available_recovery_sources=rec,
            evidence_reference="canonical OHLCV yearly extracts vs calendar/trading_calendar.csv",
            data_quality=dq,
            recovery_status="OPEN", responsible_agent="Agent 7"))
    # dedup research rows absent from canonical keys
    n_dedup = n_nonuniverse = 0
    with open(DEDUP, newline="") as f:
        for r in csv.DictReader(f):
            n_dedup += 1
            if (r["symbol"], r["trade_date"]) in canon_keys:
                continue  # already represented in canonical generation
            n_nonuniverse += 1
            g = r.get("geometry_status", "")
            cls = "AVAILABLE_NOT_IMPORTED" if g == "GEOMETRY_PASS" else "SOURCE_CONFLICT"
            ohlcv_rows.append(gap_row(
                trading_date=r["trade_date"], symbol=r["symbol"],
                security_id="", missing_data_type="OHLCV",
                missing_field="canonical_admission",
                gap_classification=cls,
                source_repository="jaljala044/Nepse-master-data",
                source_branch="agent8/l4-canonical-release-integration",
                source_commit_sha="49b9e8bf4",
                source_file_path="evidence/agent8_deduplicated_research_history_2026-12-04.csv",
                available_recovery_sources=r.get("source_id", ""),
                evidence_reference="dedup bundle populations per agent6_qualified_populations_agent8_2026-12-03.json",
                data_quality=f"population={r.get('population')}; lifecycle={r.get('lifecycle_status')}; geometry={g}; verification={r.get('verification_status')}",
                recovery_status="HOLD_LEDGER_COVERAGE_DECISION", responsible_agent="Agent 8"))
    # canonical field nulls / geometry violations
    for k, v in can["null_counts"].items():
        if v:
            ohlcv_rows.append(gap_row(
                missing_data_type="OHLCV", missing_field=k,
                actual_record_count=v, gap_classification="PARTIALLY_AVAILABLE",
                source_file_path="release-assets/generations/rel-2026-12-05a/canonical/",
                evidence_reference="canonical_ohlcv_stats", responsible_agent="Agent 8"))
    for g in can["geometry_violations"][:1000]:
        ohlcv_rows.append(gap_row(
            trading_date=g["trade_date"], symbol=g["symbol"],
            missing_data_type="OHLCV", missing_field="ohlc_geometry",
            gap_classification="SOURCE_CONFLICT",
            source_file_path="release-assets/generations/rel-2026-12-05a/canonical/",
            data_quality=json.dumps(g), recovery_status="OPEN", responsible_agent="Agent 7"))

    write_csv(os.path.join(OUT, "missing_ohlcv_records.csv"),
              ["trading_date", "symbol", "security_id", "missing_data_type",
               "missing_field", "expected_record_count", "actual_record_count",
               "missing_record_count", "gap_classification", "source_repository",
               "source_branch", "source_commit_sha", "source_file_path",
               "source_sha256", "available_recovery_sources", "evidence_reference",
               "data_quality", "recovery_status", "responsible_agent"],
              ohlcv_rows)

    # ---------- D32-D37 supplementary registers ----------
    # trade counts: canonical schema carries no n_txn -> UNAUTHENTICATED note rows per year
    # (emitted as summary, not 211k rows)
    tradecount_note = [{
        "trading_date": "", "missing_data_type": "TRADE_COUNT", "missing_field": "n_txn",
        "expected_record_count": "", "actual_record_count": "",
        "gap_classification": "UNAUTHENTICATED",
        "evidence_reference": "canonical schema carries OHLCV+volume only; n_txn exists only in floorsheet-reconstructed research dataset (35,287 rows, 112 sessions)",
        "recovery_status": "OPEN", "responsible_agent": "Agent 3"}]

    summary = {
        "audit": "D26-D37 OHLCV and turnover completeness",
        "canonical_ledger_rows": len(ledger),
        "ledger_rows_by_year": {str(k): v for k, v in sorted(year_counts.items())},
        "ledger_dimension_counts": dict(dim),
        "canonical_ohlcv": {k: v for k, v in can.items()
                            if k not in ("distinct_dates", "geometry_violations", "duplicate_keys")},
        "canonical_ohlcv_n_dates": can["n_dates"],
        "canonical_ohlcv_first_last": [can["distinct_dates"][0], can["distinct_dates"][-1]],
        "canonical_geometry_violation_sample": can["geometry_violations"][:20],
        "dedup_bundle": {k: v for k, v in dd.items() if k != "symbol_dates"},
        "open_sessions_missing_canonical_ohlcv": sorted(open_set - canon_dates),
        "open_sessions_missing_canonical_but_dedup_covered": sorted(
            (open_set - canon_dates) & all_dedup_dates),
        "open_sessions_missing_canonical_but_srijan_covered": sorted(
            (open_set - canon_dates) - all_dedup_dates & srijan_dates),
        "open_sessions_missing_all_ohlcv": sorted(
            (open_set - canon_dates) - all_dedup_dates - srijan_dates),
        "srijan_daily_dates": len(srijan_dates),
        "dedup_rows_scanned": n_dedup,
        "dedup_rows_absent_from_canonical": n_nonuniverse,
        "missing_canonical_dates_weekday_histogram": dict(Counter(
            __import__("datetime").date.fromisoformat(d).strftime("%a")
            for d in (open_set - canon_dates))),
        "n_missing_turnover_records": len(missing_turnover_rows),
        "turnover_missing_classification": dict(Counter(r["gap_classification"] for r in missing_turnover_rows)),
        "n_ohlcv_register_rows": len(ohlcv_rows),
        "trade_count_note": tradecount_note,
        "admitted_records": 0,
    }
    write_json(os.path.join(OUT, "ohlcv_turnover_audit_summary.json"), summary)
    print(json.dumps({k: summary[k] for k in
                      ("canonical_ledger_rows", "n_missing_turnover_records",
                       "turnover_missing_classification", "n_ohlcv_register_rows",
                       "canonical_ohlcv_n_dates")}, indent=1))
    print("missing canonical ohlcv dates:", summary["open_sessions_missing_canonical_ohlcv"])
    print("dedup:", dd["rows"], dd["populations"], dd["geometry"])


if __name__ == "__main__":
    main()
