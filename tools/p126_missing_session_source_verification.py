#!/usr/bin/env python3
"""P126/P20 — raw-source verification for the 941 P301 missing sessions.

Verifies every source path recorded in the P301 full-session disposition
ledger for the 941 expected sessions that have no P296 reconstruction
output. For each referenced staging artifact it records byte length,
SHA-256, schema, row count, symbol coverage, date identity and parse
status, then emits a one-row-per-date adjudication ledger.

Fail-closed: missing files, parse failures, ambiguous dates and empty or
header-only artifacts are recorded explicitly. No NO_TRADE inference, no
canonical admission, admitted_records=0, production_activation=false.

Usage:
  run       --staging ROOT [ROOT ...]   (roots contain data/staging/...)
  validate                                 (offline check of committed CSVs)
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter
from datetime import date as date_cls, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

P301_LEDGER = EV / "p301_full_session_disposition_2026-12-16.csv"
P301_SUMMARY = EV / "p301_full_session_disposition_2026-12-16.json"

STAMP = "2026-12-17"
OUT_PATHS_CSV = EV / f"p126_missing_source_paths_{STAMP}.csv"
OUT_DATE_CSV = EV / f"p126_missing_date_adjudication_{STAMP}.csv"
OUT_JSON = EV / f"p126_missing_source_verification_{STAMP}.json"
DOC = ROOT / "docs" / f"P126_P20_MISSING_SESSION_SOURCE_VERIFICATION_{STAMP}.md"

# Ledger paths are repo-relative: data/staging/<rest>. Staging roots are
# directories that themselves contain data/staging (or are the staging dir).
LEDGER_PREFIX = "data/staging/"

# Lineage classes. OHLCV daily-bar archives share the NEPSE history API
# upstream and are NOT independent corroboration of each other; floorsheet
# transaction captures are the independent evidence class.
LINEAGE_CLASS = {
    "srijan_nepse_data": "SRIJAN_EOD__NEPSE_HISTORY_API_LINEAGE",
    "kaggle_floorsheet": "KAGGLE_FLOORSHEET_TXN",
    "nepse_historical_floorsheet": "NEPSE_HISTORICAL_FLOORSHEET_TXN__KAGGLE_LINEAGE",
    "rajeevpaudel_floorsheet_raw": "RAJEEVPAUDEL_FLOORSHEET_TXN",
    "chukul_floorsheet": "CHUKUL_FLOORSHEET_TXN",
    "hf_floorsheet": "HF_FLOORSHEET_TXN",
    "mazinod13_floorsheet": "MAZINOD13_FLOORSHEET_TXN",
    "samir_floorsheet_2026-04": "SAMIR_FLOORSHEET_TXN",
    "samir_repo_floorsheet": "SAMIR_REPO_FLOORSHEET_TXN",
    "yonepse_floorsheet_gaps": "YONEPSE_FLOORSHEET_TXN",
    "yonepse_floorsheet_tail": "YONEPSE_FLOORSHEET_TXN",
    "nepse_floorsheet_monthly": "NEPSE_FLOORSHEET_MONTHLY_TXN",
}

FIELDNAMES_PATH = [
    "date", "ledger_disposition", "source_path", "lineage_class",
    "ledger_lineage", "resolved_root", "found", "bytes", "sha256",
    "format", "schema_status", "row_count", "symbol_count",
    "distinct_dates", "date_identity_status", "duplicate_key_count",
    "parse_status", "notes",
]

FIELDNAMES_DATE = [
    "date", "p301_disposition", "calendar_status", "expected_open",
    "source_path_count", "paths_found", "paths_missing",
    "floorsheet_paths_found", "daily_bar_paths_found",
    "all_sources_verified", "any_parse_failure", "any_empty_or_header_only",
    "adjudicated_disposition", "reason", "admitted_records",
]


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def open_maybe_gz(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", newline="", errors="replace")
    return open(path, "r", newline="", errors="replace")


def lineage_of(rel: str) -> str:
    rest = rel[len(LEDGER_PREFIX):] if rel.startswith(LEDGER_PREFIX) else rel
    top = rest.split("/", 1)[0]
    return LINEAGE_CLASS.get(top, "UNMAPPED:" + top)


def inspect_csv(path: Path, date: str):
    """Generic CSV inspection for srijan daily / floorsheet layouts."""
    with open_maybe_gz(path) as f:
        rows = list(csv.reader(f))
    if not rows:
        return {"format": "csv", "schema_status": "EMPTY_FILE",
                "row_count": 0, "symbol_count": 0, "distinct_dates": 0,
                "date_identity_status": "NO_ROWS", "duplicate_key_count": 0,
                "parse_status": "EMPTY"}
    header = [h.strip().lower() for h in rows[0]]
    body = [r for r in rows[1:] if any(c.strip() for c in r)]
    if not body:
        return {"format": "csv", "schema_status": "HEADER_ONLY",
                "row_count": 0, "symbol_count": 0, "distinct_dates": 0,
                "date_identity_status": "NO_ROWS", "duplicate_key_count": 0,
                "parse_status": "HEADER_ONLY"}

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    sym_i = col("symbol")
    date_i = col("date")
    key_i = col("transaction_no", "transact. no.", "#", "id")
    symbols = set()
    dates = set()
    keys = Counter()
    bad_date_rows = 0
    for r in body:
        if sym_i is not None and sym_i < len(r):
            symbols.add(r[sym_i].strip())
        if date_i is not None and date_i < len(r):
            d = r[date_i].strip()
            dates.add(d)
            if d != date:
                bad_date_rows += 1
        if key_i is not None and key_i < len(r):
            keys[r[key_i].strip()] += 1
    dup_keys = sum(v - 1 for v in keys.values() if v > 1)
    schema_ok = sym_i is not None and date_i is not None
    if not schema_ok:
        schema_status = "UNRECOGNIZED_HEADER:" + "|".join(header[:8])
    elif "transaction_no" in header or "transact. no." in header or "buyer" in header:
        schema_status = "FLOORSHEET_TXN"
    else:
        schema_status = "DAILY_OHLCV"
    if bad_date_rows:
        date_status = f"MISMATCH_ROWS={bad_date_rows}"
    elif dates == {date}:
        date_status = "ALL_ROWS_MATCH"
    elif not dates:
        date_status = "NO_DATE_COLUMN_VALUES"
    else:
        date_status = "MULTIPLE_DATES:" + "|".join(sorted(dates)[:5])
    parse_status = "OK" if schema_ok else "UNRECOGNIZED_SCHEMA"
    return {"format": "csv", "schema_status": schema_status,
            "row_count": len(body), "symbol_count": len(symbols),
            "distinct_dates": len(dates), "date_identity_status": date_status,
            "duplicate_key_count": dup_keys, "parse_status": parse_status}


def inspect_json_floorsheet(path: Path, date: str):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"format": "json", "schema_status": "JSON_PARSE_ERROR",
                "row_count": 0, "symbol_count": 0, "distinct_dates": 0,
                "date_identity_status": "PARSE_ERROR",
                "duplicate_key_count": 0,
                "parse_status": "FAIL:" + str(exc)[:80]}
    if isinstance(data, dict):
        # tolerate {"transactions": [...]} wrappers
        for v in data.values():
            if isinstance(v, list):
                data = v
                break
    if not isinstance(data, list):
        return {"format": "json", "schema_status": "UNEXPECTED_JSON_SHAPE",
                "row_count": 0, "symbol_count": 0, "distinct_dates": 0,
                "date_identity_status": "NO_ROWS", "duplicate_key_count": 0,
                "parse_status": "UNRECOGNIZED_SCHEMA"}
    if not data:
        return {"format": "json", "schema_status": "EMPTY_LIST",
                "row_count": 0, "symbol_count": 0, "distinct_dates": 0,
                "date_identity_status": "NO_ROWS", "duplicate_key_count": 0,
                "parse_status": "EMPTY"}

    # A caller-supplied date is not evidence of file identity. Chukul's
    # documented capture layout is .../bydate/YYYY-MM-DD.json; verify the
    # actual path before assigning the date to these records.
    filename_matches = (
        bool(date)
        and path.parent.name == "bydate"
        and path.parent.parent.name == "chukul_floorsheet"
        and path.name == f"{date}.json"
    )
    record_dates = []
    date_keys = ("date", "trade_date", "business_date", "transaction_date")
    for rec in data:
        if not isinstance(rec, dict):
            continue
        for key in date_keys:
            value = rec.get(key)
            if value not in (None, ""):
                raw = str(value).strip()
                # Permit only an ISO date or ISO datetime; do not infer
                # locale-specific or partially valid timestamp formats.
                try:
                    parsed_date = (date_cls.fromisoformat(raw) if len(raw) == 10
                                   else datetime.fromisoformat(
                                       raw.replace("Z", "+00:00")).date())
                    record_dates.append(parsed_date.isoformat())
                except (TypeError, ValueError, OverflowError):
                    record_dates.append("__UNPARSEABLE__")
    if not filename_matches:
        date_status = "FILENAME_DATE_MISMATCH"
    elif "__UNPARSEABLE__" in record_dates:
        date_status = "RECORD_DATE_UNPARSEABLE"
    elif any(value != date for value in record_dates):
        date_status = "RECORD_DATE_MISMATCH"
    else:
        date_status = "BYDATE_FILENAME_AND_RECORDS" if record_dates else "BYDATE_FILENAME"

    symbols = set()
    keys = Counter()
    for rec in data:
        if isinstance(rec, dict):
            if "symbol" in rec:
                symbols.add(str(rec["symbol"]).strip())
            for k in ("transaction", "transaction_no", "id", "transact_no"):
                if k in rec:
                    keys[str(rec[k]).strip()] += 1
                    break
    dup_keys = sum(v - 1 for v in keys.values() if v > 1)
    schema_ok = bool(symbols) and bool(keys)
    return {"format": "json",
            "schema_status": "FLOORSHEET_TXN_JSON" if schema_ok else "UNRECOGNIZED_JSON_SCHEMA",
            "row_count": len(data), "symbol_count": len(symbols),
            "distinct_dates": len(set(record_dates)) if record_dates else (1 if filename_matches else 0),
            "date_identity_status": date_status,
            "duplicate_key_count": dup_keys,
            "parse_status": "OK" if schema_ok else "UNRECOGNIZED_SCHEMA"}


def resolve_candidates(rel: str, staging_roots):
    """Return only regular files confined to the expected staging path.

    Reject symlinks in every path component (including parent directories):
    lexical path checks alone allow a bydate file or directory symlink to
    redirect inspection outside the authorized staging tree.
    """
    out = []
    if not isinstance(rel, str) or not rel.startswith(LEDGER_PREFIX):
        return out
    relative = Path(rel[len(LEDGER_PREFIX):])
    if (relative.is_absolute() or not relative.parts
            or any(part in ("", ".", "..") for part in relative.parts)):
        return out

    for root in staging_roots:
        root = Path(root)
        # root may be the repo clone (contains data/staging) or staging dir
        for base in (root / LEDGER_PREFIX.rstrip("/"),
                     root if root.name == "staging" else None):
            if base is None or not base.is_dir():
                continue
            cand = base / relative
            # Do not follow a file symlink or a symlinked directory anywhere
            # below the explicitly authorized staging root.
            current = base
            symlinked = False
            for part in relative.parts:
                current = current / part
                if current.is_symlink():
                    symlinked = True
                    break
            if symlinked or not cand.is_file():
                continue
            try:
                resolved_base = base.resolve(strict=True)
                resolved_cand = cand.resolve(strict=True)
                resolved_cand.relative_to(resolved_base)
            except (OSError, RuntimeError, ValueError):
                continue
            # Chukul's bydate convention is identity-bearing: require the
            # resolved file to remain in the expected bydate directory and
            # retain the date filename. The date itself is checked against
            # the ledger in inspect_json_floorsheet().
            if (relative.parts[:2] == ("chukul_floorsheet", "bydate")
                    and (resolved_cand.parent !=
                         (resolved_base / "chukul_floorsheet" / "bydate")
                         or resolved_cand.name != relative.name)):
                continue
            out.append((str(root), cand))
    return out


def run(staging_roots):
    ledger = list(csv.DictReader(P301_LEDGER.open(newline="")))
    missing = [r for r in ledger if r["disposition"].startswith("MISSING")]
    if len(missing) != 941:
        raise SystemExit(f"expected 941 missing rows, got {len(missing)}")

    path_rows = []
    date_rows = []
    for r in missing:
        date = r["date"]
        rel_paths = [p.strip() for p in r["source_paths"].split(";") if p.strip()]
        found = 0
        missing_paths = 0
        floorsheet_found = 0
        daily_found = 0
        any_parse_fail = False
        any_empty = False
        daily_ok = False
        floorsheet_header_only = False
        all_verified = bool(rel_paths)
        for rel in rel_paths:
            cands = resolve_candidates(rel, staging_roots)
            row = {
                "date": date, "ledger_disposition": r["disposition"],
                "source_path": rel, "lineage_class": lineage_of(rel),
                "ledger_lineage": r["source_lineages_path_indicated"],
                "resolved_root": "", "found": "false", "bytes": "",
                "sha256": "", "format": "", "schema_status": "",
                "row_count": "", "symbol_count": "", "distinct_dates": "",
                "date_identity_status": "", "duplicate_key_count": "",
                "parse_status": "NOT_FOUND", "notes": "",
            }
            if not cands:
                missing_paths += 1
                all_verified = False
                notes = []
                if date < "2015-01-01":
                    notes.append("PRE_2015_WINDOW_NO_STAGED_SOURCE")
                row["notes"] = ";".join(notes)
                path_rows.append(row)
                continue
            # verify every located copy; emit one row per located copy
            for root_label, cand in cands:
                row = dict(row)
                row["resolved_root"] = root_label
                row["found"] = "true"
                row["bytes"] = cand.stat().st_size
                row["sha256"] = sha256_file(cand)
                try:
                    if cand.suffix == ".json":
                        insp = inspect_json_floorsheet(cand, date)
                    else:
                        insp = inspect_csv(cand, date)
                except (OSError, UnicodeDecodeError, csv.Error) as exc:
                    insp = {"format": "", "schema_status": "READ_ERROR",
                            "row_count": "", "symbol_count": "",
                            "distinct_dates": "", "date_identity_status": "",
                            "duplicate_key_count": "",
                            "parse_status": "FAIL:" + str(exc)[:80]}
                row.update(insp)
                if (insp.get("date_identity_status", "").endswith("MISMATCH")
                        or insp.get("date_identity_status", "").endswith("UNPARSEABLE")):
                    all_verified = False
                if (insp["parse_status"].startswith("FAIL")
                        or insp["parse_status"] == "UNRECOGNIZED_SCHEMA"):
                    any_parse_fail = True
                    all_verified = False
                if insp["schema_status"] in ("EMPTY_FILE", "HEADER_ONLY", "EMPTY_LIST"):
                    any_empty = True
                    all_verified = False
                    if "FLOORSHEET" in row["lineage_class"]:
                        floorsheet_header_only = True
                elif insp["parse_status"] == "OK" and int(insp["row_count"] or 0) > 0:
                    if "FLOORSHEET" in row["lineage_class"]:
                        pass
                    else:
                        daily_ok = True
                if "FLOORSHEET" in row["lineage_class"] or "FLOORSHEET" in insp["schema_status"]:
                    floorsheet_found += 1
                else:
                    daily_found += 1
                path_rows.append(row)
            found += 1
        # date-level adjudication
        if not rel_paths:
            disp = "NO_SOURCE_PATHS_RECORDED"
            reason = "P301 ledger recorded no source path for this date."
        elif missing_paths == len(rel_paths):
            if date < "2015-01-01":
                disp = "NO_AUTHORIZED_RAW_SOURCE_PRE_2015"
                reason = ("All ledger source paths absent from authorized "
                          "staging roots; staged OHLCV archives begin "
                          "2014-12-31/2015-01-01 and the 2011-2014 tier "
                          "window was purged. Absence is not evidence of "
                          "no-trade.")
            else:
                disp = "SOURCE_PATH_NOT_FOUND"
                reason = "Ledger source path(s) absent from authorized staging roots."
        elif all_verified and not any_parse_fail and not any_empty:
            disp = "RAW_SOURCES_VERIFIED_PENDING_RECONSTRUCTION"
            reason = ("Every ledger source artifact located, hashed and "
                      "parsed; date remains MISSING_RECON_OUTPUT until a "
                      "valid reconstruction is produced.")
        elif (floorsheet_header_only and daily_ok and not any_parse_fail
              and missing_paths == 0):
            disp = "DAILY_BARS_VERIFIED_FLOORSHEET_HEADER_ONLY"
            reason = ("Daily OHLCV bars verified with rows, but every "
                      "floorsheet transaction capture for this date is "
                      "header-only/empty. Trading is evidenced by daily "
                      "bars; header-only floorsheets are suspected scrape "
                      "gaps, NOT proof of no-trade. Transaction-level "
                      "reconstruction remains impossible from these "
                      "sources.")
        else:
            disp = "RAW_SOURCE_PARTIAL_OR_INVALID"
            reason = "Some sources missing or failed parse/empty checks; see path rows."
        date_rows.append({
            "date": date, "p301_disposition": r["disposition"],
            "calendar_status": r["calendar_status"],
            "expected_open": r["expected_open"],
            "source_path_count": len(rel_paths),
            "paths_found": found - (0 if found else 0),
            "paths_missing": missing_paths,
            "floorsheet_paths_found": floorsheet_found,
            "daily_bar_paths_found": daily_found,
            "all_sources_verified": "true" if all_verified and rel_paths else "false",
            "any_parse_failure": "true" if any_parse_fail else "false",
            "any_empty_or_header_only": "true" if any_empty else "false",
            "adjudicated_disposition": disp,
            "reason": reason,
            "admitted_records": 0,
        })

    # fix paths_found accounting: 'found' counted per rel path with >=1 copy
    # recompute precisely
    for dr in date_rows:
        rels = [p.strip() for p in next(
            x["source_paths"] for x in missing if x["date"] == dr["date"]
        ).split(";") if p.strip()]
        dr["paths_found"] = sum(
            1 for rel in rels
            if any(pr["source_path"] == rel and pr["found"] == "true"
                   for pr in path_rows))

    summary = {
        "artifact": "p126_missing_session_source_verification",
        "generated_at": utcnow(),
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "input_ledger": P301_LEDGER.name,
        "input_ledger_sha256": sha256_file(P301_LEDGER),
        "staging_roots": [str(Path(s).resolve()) for s in staging_roots],
        "counts": {
            "missing_dates": len(date_rows),
            "source_paths_referenced": sum(
                int(d["source_path_count"]) for d in date_rows),
            "path_rows_emitted": len(path_rows),
            "paths_found": sum(1 for p in path_rows if p["found"] == "true"),
            "paths_not_found": sum(1 for p in path_rows if p["found"] == "false"),
            "by_adjudicated_disposition": dict(Counter(
                d["adjudicated_disposition"] for d in date_rows)),
            "admitted_records": 0,
        },
        "controls": {
            "no_trade_inference": True,
            "missing_output_is_not_no_trade": True,
            "shared_upstream_lineage_not_independent": (
                "SRIJAN_EOD__NEPSE_HISTORY_API_LINEAGE shares upstream with "
                "chukul/menace/aabishkar2/zeuton/sharehub_ltp/"
                "sharesansar_history OHLCV archives; floorsheet transaction "
                "captures are the independent class."),
            "production_activation": False,
        },
        "admitted_records": 0,
        "production_activation": False,
    }

    with OUT_PATHS_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES_PATH)
        w.writeheader()
        w.writerows(path_rows)
    with OUT_DATE_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES_DATE)
        w.writeheader()
        w.writerows(date_rows)
    OUT_JSON.write_text(json.dumps(
        {"summary": summary, "date_rows": date_rows}, indent=1))
    return summary


def validate():
    problems = []
    if not OUT_PATHS_CSV.is_file() or not OUT_DATE_CSV.is_file():
        print("FAIL: verification outputs missing; run `run` first")
        return 1
    ledger = list(csv.DictReader(P301_LEDGER.open(newline="")))
    missing = {r["date"]: r for r in ledger
               if r["disposition"].startswith("MISSING")}
    dates = list(csv.DictReader(OUT_DATE_CSV.open(newline="")))
    paths = list(csv.DictReader(OUT_PATHS_CSV.open(newline="")))
    if len(dates) != 941 or {d["date"] for d in dates} != set(missing):
        problems.append("date adjudication set does not match 941 P301 missing dates")
    if len({d["date"] for d in dates}) != len(dates):
        problems.append("duplicate dates in adjudication ledger")
    for d in dates:
        src = missing.get(d["date"])
        if src is None:
            continue
        if d["p301_disposition"] != src["disposition"]:
            problems.append("P301 disposition drift " + d["date"])
        if int(d["source_path_count"]) != len(
                [p for p in src["source_paths"].split(";") if p.strip()]):
            problems.append("source path count drift " + d["date"])
        if d["admitted_records"] != "0":
            problems.append("admitted_records!=0 " + d["date"])
        if d["adjudicated_disposition"] not in (
                "NO_AUTHORIZED_RAW_SOURCE_PRE_2015", "SOURCE_PATH_NOT_FOUND",
                "RAW_SOURCES_VERIFIED_PENDING_RECONSTRUCTION",
                "DAILY_BARS_VERIFIED_FLOORSHEET_HEADER_ONLY",
                "RAW_SOURCE_PARTIAL_OR_INVALID", "NO_SOURCE_PATHS_RECORDED"):
            problems.append("unknown adjudication " + d["date"])
    # every referenced path must appear in the path ledger
    referenced = {(d["date"], p.strip()) for d in dates for p in
                  missing[d["date"]]["source_paths"].split(";") if p.strip()}
    emitted = {(p["date"], p["source_path"]) for p in paths}
    if referenced - emitted:
        problems.append(f"{len(referenced - emitted)} referenced paths missing from path ledger")
    for p in paths:
        if p["found"] == "true" and not p["sha256"]:
            problems.append("found path without sha256 " + p["source_path"])
        if p["found"] == "true" and p["parse_status"] == "NOT_FOUND":
            problems.append("found path with NOT_FOUND parse status")
    if problems:
        for p in problems[:50]:
            print("FAIL:", p)
        return 1
    print(f"OK: {len(dates)} dates adjudicated, {len(paths)} path rows, "
          f"admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--staging", nargs="+", required=True,
                    help="authorized staging roots (repo clones or staging dirs)")
    sub.add_parser("validate")
    args = ap.parse_args()
    if args.cmd == "run":
        s = run(args.staging)
        print(json.dumps(s["counts"], indent=1))
    else:
        sys.exit(validate())


if __name__ == "__main__":
    main()
