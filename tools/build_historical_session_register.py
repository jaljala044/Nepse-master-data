#!/usr/bin/env python3
"""Build NEPSE historical session register and coverage deliverables.

Joins the project trading calendar, rajeevpaudel archive inventory, attached
calendar evidence, and local staged OHLCV/index sources into the
nepse_historical_validation deliverable set. Read-only with respect to source
payloads; all classifications are review candidates unless explicitly
exchange-verified.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "nepse_historical_validation"
NPT = timezone(timedelta(hours=5, minutes=45))
START, END = "2011-01-01", "2026-11-27"
OPEN_STATUS = {"verified_open", "project_accepted_open", "verified_exceptional_open"}


def read_csv(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def dates_from_csv(path: Path, date_keys=("trade_date", "date")):
    out = set()
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rdr = csv.DictReader(f)
            for r in rdr:
                for k in date_keys:
                    if k in r and r[k]:
                        out.add(r[k][:10])
                        break
    except Exception:
        pass
    return out


def evidence_sets() -> dict[str, set[str]]:
    ev: dict[str, set[str]] = defaultdict(set)
    hf = ROOT / "data/staging/hf_indices"
    if hf.exists():
        for p in hf.glob("*.csv.gz"):
            ev["hf_index"].add(p.stem.replace(".csv", ""))
    srijan = ROOT / "data/staging/srijan_nepse_data/daily"
    if srijan.exists():
        for p in srijan.glob("*/*.csv"):
            ev["srijan_daily"].add(p.stem)
    zeuton = ROOT / "data/staging/zeuton/nepse_prices.csv"
    if zeuton.exists():
        with open(zeuton, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("date"):
                    ev["zeuton"].add(r["date"][:10])
    for p in (ROOT / "data/staging/chukul_ohlcv_2015_2026").glob("chukul_ohlcv_*.csv"):
        ev["chukul"].update(dates_from_csv(p))
    chukul_hist = ROOT / "data/staging/chukul_historydata"
    if chukul_hist.exists():
        for p in chukul_hist.glob("*.json"):
            try:
                d = json.loads(p.read_text())
                for ts in d.get("t", []):
                    ev["chukul"].add(datetime.fromtimestamp(ts, tz=NPT).date().isoformat())
            except Exception:
                continue
    for p in (ROOT / "data/staging/sharesansar_ohlcv_2015_2026").glob("sharesansar_ohlcv_*.csv"):
        ev["sharesansar"].update(dates_from_csv(p))
    menace = ROOT / "data/staging/menace_full/data/subindices/unadjusted"
    if menace.exists():
        for p in menace.glob("*.csv"):
            ev["menace_index"].update(dates_from_csv(p))
    return ev


def main() -> int:
    OUT.mkdir(exist_ok=True)
    cal = [r for r in read_csv(ROOT / "calendar/trading_calendar.csv") if START <= r["date"] <= END]
    open_rows = [r for r in cal if r["status"] in OPEN_STATUS]
    baseline_dates = sorted(r["date"] for r in open_rows)
    cal_by_date = {r["date"]: r for r in cal}

    inv_rows = read_csv(OUT / "archive_inventory_validated.csv")
    inv_by_date = {r["date"]: r for r in inv_rows}
    recon = {r["date"]: r for r in read_csv(OUT / "reconciliation.csv")} if (OUT / "reconciliation.csv").exists() else {}
    oms = {r["business_date"]: r for r in read_csv(OUT / "official_market_summary_raw/official_market_summary.csv")}
    ask_cal = {r["date"]: r for r in read_csv(OUT / "browser_observations/asknepse_calendar.csv")}
    ask_floor = {r["date"]: r for r in read_csv(OUT / "browser_observations/asknepse_floorsheet.csv")}
    fs_val = {}
    fs_path = OUT / "floorsheet_file_validation.csv"
    if fs_path.exists():
        for r in read_csv(fs_path):
            fs_val[r["date"]] = r

    ev = evidence_sets()
    src_names = ["hf_index", "srijan_daily", "zeuton", "chukul", "sharesansar", "menace_index"]

    def sources_for(d: str) -> list[str]:
        s = [k for k in src_names if d in ev.get(k, set())]
        if ask_cal.get(d, {}).get("provider_status") == "traded":
            s.append("asknepse_calendar")
        if d in oms:
            s.append("official_market_summary")
        if d in ask_floor:
            s.append("asknepse_floorsheet")
        if fs_val.get(d, {}).get("proves_trading_activity") == "TRUE":
            s.append("floorsheet_archive_validated")
        return s

    def classify(d: str) -> str:
        c = cal_by_date.get(d, {})
        st = c.get("status", "")
        if d == "2016-09-03":
            return "CONFLICT"
        if st == "verified_exceptional_closed":
            return "VERIFIED_EXCEPTIONAL_CLOSED"
        if st in ("verified_closed",):
            return "VERIFIED_CLOSED"
        if st == "verified_exceptional_open":
            return "VERIFIED_EXCEPTIONAL_OPEN"
        srcs = sources_for(d)
        if d in oms:
            return "EXCHANGE_VERIFIED_OPEN"
        if len(srcs) >= 2:
            return "MULTI_SOURCE_VERIFIED_OPEN_CANDIDATE"
        if len(srcs) == 1 or st in OPEN_STATUS:
            return "SINGLE_SOURCE_OPEN"
        return "UNKNOWN"

    register = []
    for d in baseline_dates:
        inv = inv_by_date.get(d, {})
        srcs = sources_for(d)
        register.append({
            "date": d,
            "calendar_status": cal_by_date[d]["status"],
            "calendar_source_id": cal_by_date[d].get("source_id", ""),
            "in_archive_inventory": "TRUE" if inv else "FALSE",
            "archive_path": inv.get("archive_path", ""),
            "archive_observation": inv.get("archive_observation", ""),
            "reconciliation_classification": recon.get(d, {}).get("classification", ""),
            "asknepse_status": ask_cal.get(d, {}).get("provider_status", ""),
            "official_market_summary": "TRUE" if d in oms else "FALSE",
            "evidence_sources": "|".join(srcs),
            "evidence_source_count": len(srcs),
            "floorsheet_validated": fs_val.get(d, {}).get("validation_status", ""),
            "floorsheet_valid_transactions": fs_val.get(d, {}).get("valid_transaction_count", ""),
            "classification": classify(d),
        })
    with open(OUT / "all_3630_session_register.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(register[0].keys()))
        w.writeheader(); w.writerows(register)

    missing = [r for r in inv_rows if r["archive_observation"] == "NO_PATH_IN_ARCHIVE"]
    def missing_row(r):
        d = r["date"]
        reg = next((x for x in register if x["date"] == d), None)
        return {
            "date": d,
            "archive_revision": r["archive_revision"],
            "calendar_status": cal_by_date.get(d, {}).get("status", ""),
            "reconciliation_classification": recon.get(d, {}).get("classification", ""),
            "asknepse_status": ask_cal.get(d, {}).get("provider_status", ""),
            "official_market_summary": "TRUE" if d in oms else "FALSE",
            "evidence_sources": "|".join(sources_for(d)),
            "evidence_source_count": len(sources_for(d)),
            "classification": reg["classification"] if reg else "NOT_IN_BASELINE",
            "review_requirement": r.get("review_requirement", ""),
        }
    m1114 = [missing_row(r) for r in missing if "2011" <= r["date"][:4] <= "2014"]
    m1925 = [missing_row(r) for r in missing if "2019" <= r["date"][:4] <= "2025"]
    for name, rows in [("missing_sessions_2011_2014.csv", m1114), ("missing_sessions_2019_2025.csv", m1925)]:
        with open(OUT / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader(); w.writerows(rows)
    all_missing_rows = [missing_row(r) for r in missing]
    recovered = [r for r in all_missing_rows if r["evidence_source_count"] >= 2 or r["official_market_summary"] == "TRUE" or r["asknepse_status"] == "traded"]
    with open(OUT / "recovered_historical_sessions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(m1114[0].keys()) if m1114 else list(m1925[0].keys()))
        w.writeheader(); w.writerows(recovered)
    unresolved = [r for r in (m1114 + m1925) if r["classification"] in ("SINGLE_SOURCE_OPEN", "UNKNOWN", "NOT_IN_BASELINE")]
    with open(OUT / "unresolved_sessions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(m1114[0].keys()))
        w.writeheader(); w.writerows(unresolved)
    conflict_rows = []
    for d in sorted(cal_by_date):
        if not (START <= d <= END):
            continue
        st = cal_by_date[d].get("status", "")
        srcs = sources_for(d)
        inv = inv_by_date.get(d, {})
        issue = None
        rec = None
        if d == "2016-09-03":
            issue = "SATURDAY_DISPUTED_DATE"
            rec = "CONFLICT"
        elif d == "2025-12-02":
            issue = "VENDOR_NO_SESSION_VS_OFFICIAL_POSITIVE"
            rec = "EXCHANGE_VERIFIED_OPEN"
        elif st in ("verified_closed", "verified_exceptional_closed") and (len(srcs) >= 2 or d in oms or ask_cal.get(d, {}).get("provider_status") == "traded"):
            issue = "CLOSED_BUT_POSITIVE_EVIDENCE"
            rec = "CONFLICT"
        elif st in OPEN_STATUS and len(srcs) == 0 and d not in oms:
            issue = "OPEN_NO_LOCAL_EVIDENCE"
            rec = "UNKNOWN"
        if issue:
            row = {
                "date": d,
                "calendar_status": st,
                "calendar_source_id": cal_by_date[d].get("source_id", ""),
                "in_archive_inventory": "TRUE" if inv else "FALSE",
                "archive_path": inv.get("archive_path", ""),
                "archive_observation": inv.get("archive_observation", ""),
                "reconciliation_classification": recon.get(d, {}).get("classification", ""),
                "asknepse_status": ask_cal.get(d, {}).get("provider_status", ""),
                "official_market_summary": "TRUE" if d in oms else "FALSE",
                "evidence_sources": "|".join(srcs),
                "evidence_source_count": len(srcs),
                "floorsheet_validated": fs_val.get(d, {}).get("validation_status", ""),
                "floorsheet_valid_transactions": fs_val.get(d, {}).get("valid_transaction_count", ""),
                "classification": rec,
                "issue": issue,
                "recommended_classification": rec,
                "notes": recon.get(d, {}).get("notes", ""),
            }
            conflict_rows.append(row)
    with open(OUT / "calendar_conflicts.csv", "w", newline="") as f:
        fields = list(register[0].keys()) + ["issue", "recommended_classification", "notes"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(conflict_rows)

    # annual coverage
    years = sorted({d[:4] for d in baseline_dates})
    ann = []
    for y in years:
        reg_y = [r for r in register if r["date"].startswith(y)]
        inv_y = [r for r in inv_rows if r["date"].startswith(y)]
        fs_y = [r for r in fs_val.values() if r["date"].startswith(y)]
        cls = Counter(r["classification"] for r in reg_y)
        valid_contracts = sum(int(float(r.get("valid_transaction_count") or 0)) for r in fs_y)
        missing_n = sum(1 for r in inv_y if r["archive_observation"] == "NO_PATH_IN_ARCHIVE")
        located = sum(1 for r in inv_y if r["archive_path"])
        validated = sum(1 for r in fs_y if r.get("validation_status") == "VALIDATED")
        proves = sum(1 for r in fs_y if r.get("proves_trading_activity") == "TRUE")
        ann.append({
            "year": y, "required_dates": len(reg_y), "files_located": located,
            "files_validated": validated, "files_proving_trading": proves,
            "valid_floorsheet_contracts": valid_contracts,
            "official_market_summary_evidence": sum(1 for r in reg_y if r["official_market_summary"] == "TRUE"),
            "multi_source_candidates": cls.get("MULTI_SOURCE_VERIFIED_OPEN_CANDIDATE", 0),
            "exchange_verified_open": cls.get("EXCHANGE_VERIFIED_OPEN", 0),
            "single_source_open": cls.get("SINGLE_SOURCE_OPEN", 0),
            "verified_closed": cls.get("VERIFIED_CLOSED", 0),
            "conflicts": cls.get("CONFLICT", 0),
            "unknown": cls.get("UNKNOWN", 0),
            "missing_archive_dates": missing_n,
            "calendar_verified_open": sum(1 for r in reg_y if r["calendar_status"] == "verified_open"),
            "verification_pct": round(100.0 * (cls.get("EXCHANGE_VERIFIED_OPEN", 0) + cls.get("MULTI_SOURCE_VERIFIED_OPEN_CANDIDATE", 0)) / max(1, len(reg_y)), 2),
            "blockers": "; ".join(blockers_for(y, missing_n, cls)),
        })
    with open(OUT / "annual_coverage_report.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ann[0].keys()))
        w.writeheader(); w.writerows(ann)

    # broker coverage from floorsheet validation
    broker = defaultdict(lambda: [0, 0])
    for r in fs_val.values():
        y = r["date"][:4]
        rows = int(float(r.get("row_count") or 0))
        miss = int(float(r.get("missing_broker_rows") or 0))
        broker[y][0] += rows; broker[y][1] += miss
    with open(OUT / "broker_coverage_report.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "floorsheet_rows", "missing_broker_rows", "broker_id_coverage_pct"])
        for y in sorted(broker):
            rows, miss = broker[y]
            w.writerow([y, rows, miss, round(100.0 * (rows - miss) / max(1, rows), 2)])

    cls_counts = Counter(r["classification"] for r in register)
    validation_results = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "baseline_start": START, "baseline_end": END,
        "baseline_open_sessions": len(baseline_dates),
        "prompt_claimed_sessions": 3630,
        "baseline_discrepancy": len(baseline_dates) - 3630,
        "archive_inventory_dates": len(inv_rows),
        "archive_dates_with_path": sum(1 for r in inv_rows if r["archive_path"]),
        "archive_missing_dates": len(missing),
        "classification_counts": dict(cls_counts),
        "floorsheet_files_validated_so_far": len(fs_val),
        "floorsheet_validator_log": "logs/rajeevpaudel_validation.log",
        "notes": [
            "Calendar open baseline recalculated from calendar/trading_calendar.csv statuses verified_open/project_accepted_open/verified_exceptional_open for 2011-01-01..2026-11-27.",
            "archive_inventory_validated.csv covers 2011-2025 project-accepted dates only; 2026 sessions are outside this archive inventory.",
            "2016-09-03 remains CONFLICT (Saturday; project inventory row not in calendar open set).",
            "2025-12-02 remains CONFLICT pending stronger official evidence.",
            "floorsheet_file_validation.csv is appended incrementally by tools/validate_rajeevpaudel_floorsheet.py; counts are partial until it finishes.",
        ],
    }
    (OUT / "validation_results.json").write_text(json.dumps(validation_results, indent=2))

    manifest = {
        "generated_at": validation_results["generated_at"],
        "sources": [
            {"id": "rajeevpaudel_nepse_history", "revision": "adc277640ae5d6840eea59b3a134e4dd6b502d56", "role": "floorsheet archive", "local": "nepse_historical_validation/archive_inventory_validated.csv"},
            {"id": "nepse_project_calendar", "role": "canonical session calendar", "local": "calendar/trading_calendar.csv"},
            {"id": "asknepse", "role": "browser-observed calendar/floorsheet", "local": "nepse_historical_validation/browser_observations/"},
            {"id": "nepalstock_market_summary", "role": "official market summary observations (raw pending)", "local": "nepse_historical_validation/official_market_summary_raw/"},
            {"id": "hf_indices_urekmazino69", "role": "index fixing evidence", "local": "data/staging/hf_indices/"},
            {"id": "srijan_nepse_data", "role": "daily OHLCV", "local": "data/staging/srijan_nepse_data/daily/"},
            {"id": "zeuton_kaggle", "role": "OHLCV adjusted/unadjusted", "local": "data/staging/zeuton/nepse_prices.csv"},
            {"id": "chukul_historydata", "role": "OHLCV historydata", "local": "data/staging/chukul_historydata/ + chukul_ohlcv_2015_2026/"},
            {"id": "sharesansar_scraper", "role": "recent OHLCV corroboration", "local": "data/staging/sharesansar_ohlcv_2015_2026/"},
            {"id": "menace_full", "role": "index/subindex OHLCV", "local": "data/staging/menace_full/data/subindices/"},
        ],
        "rights_note": "Third-party archives are review evidence only; redistribution rights unverified. No canonical admission performed by this package.",
    }
    (OUT / "source_manifest.json").write_text(json.dumps(manifest, indent=2))

    write_report(ann, cls_counts, validation_results)
    write_sums()
    return 0


def missing_row_list(missing, missing_row, sources_for):
    return [missing_row(r) for r in missing]


def blockers_for(y: str, missing_n: int, cls: Counter) -> list[str]:
    b = []
    if y <= "2014":
        b.append("pre-2014-05 floorsheet SOURCE_UNAVAILABLE electronically; OHLCV/index evidence only")
    if missing_n:
        b.append(f"{missing_n} archive dates lack rajeevpaudel floorsheet path")
    if cls.get("CONFLICT"):
        b.append("session conflicts require official adjudication")
    if cls.get("UNKNOWN"):
        b.append("dates with no local evidence remain UNKNOWN")
    return b or ["none"]


def write_report(ann, cls_counts, vr):
    lines = [
        "# NEPSE Historical Validation — Consolidated Report",
        "",
        f"Generated: {vr['generated_at']}",
        f"Baseline open sessions {vr['baseline_start']}..{vr['baseline_end']}: **{vr['baseline_open_sessions']}** (prompt claimed {vr['prompt_claimed_sessions']}; discrepancy {vr['baseline_discrepancy']:+d}).",
        f"Archive inventory dates: {vr['archive_inventory_dates']} ({vr['archive_dates_with_path']} with floorsheet path, {vr['archive_missing_dates']} missing).",
        "",
        "## Classification counts",
        "",
        "| classification | sessions |",
        "|---|---:|",
    ]
    for k, v in sorted(cls_counts.items()):
        lines.append(f"| {k} | {v} |")
    lines += ["", "## Annual coverage", "", "| year | required | files located | files validated | proves trading | valid contracts | official summary | multi-source | exchange | single | closed | conflict | unknown | missing archive | verified open | pct |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in ann:
        lines.append("| {year} | {required_dates} | {files_located} | {files_validated} | {files_proving_trading} | {valid_floorsheet_contracts} | {official_market_summary_evidence} | {multi_source_candidates} | {exchange_verified_open} | {single_source_open} | {verified_closed} | {conflicts} | {unknown} | {missing_archive_dates} | {calendar_verified_open} | {verification_pct} |".format(**r))
    lines += ["", "## Blockers", ""]
    lines += [f"- {r['year']}: {r['blockers']}" for r in ann if "none" not in r["blockers"]]
    lines += [
        "",
        "## Notes",
        "",
        "- floorsheet_file_validation.csv is produced incrementally; rerun tools/build_historical_session_register.py after tools/validate_rajeevpaudel_floorsheet.py finishes for final counts.",
        "- Raw official NEPSE HTTP responses still require authorized capture; browser observations are extracted evidence pending independent review.",
        "- Pre-2014-05 floorsheet remains SOURCE_UNAVAILABLE electronically; 2011-2014 sessions are adjudicated on OHLCV/index evidence only.",
    ]
    (OUT / "final_report.md").write_text("\n".join(lines) + "\n")


def write_sums():
    import hashlib
    lines = []
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            lines.append(f"{h}  {p.relative_to(OUT)}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
