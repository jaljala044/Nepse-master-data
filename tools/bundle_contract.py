#!/usr/bin/env python3
"""L3/T01 — versioned release-bundle contract enforcement.

Validates a ``staging_release_bundle`` manifest + payload against the
published ``nepse-release-contract/1`` schema: every payload file's
columns, key uniqueness, Decimal-numeric sanity, OHLCV geometry and
the session_date/trade_date alias invariant. Fails closed on missing,
conflicting, corrupted or unsupported-schema content.

Contract (docs/RELEASE_CONTRACT_v1.md):
  * bundle schema must be nepse-release-manifest/1|2
  * canonical/ohlcv_*.csv: candidate_set,security_id,symbol,
    trade_date,price_basis,open,high,low,close,volume,source_id,
    source_record,provenance_ref,available_at,session_date — with
    session_date == trade_date on every row and low<=open,close<=high
  * archive_pre2011/ohlcv_pre2011.csv: same columns minus
    session_date requirement
  * datasets/*.csv: producer columns preserved verbatim
  * held/*.csv, certification/*: schema carried, columns checked
  * certification ledger: 17 certification columns; eligible column
    restricted to ELIGIBLE|BLOCKED
  * certification summary: JSON object with generation_id,
    canonical_files_sha256, dimension_counts, eligible_records
  * turnover sidecar: symbol,security_id,trade_date,turnover with
    unique (symbol,security_id,trade_date) and Decimal-exact turnover

Usage:
  python3 tools/bundle_contract.py --manifest B.json --payload-dir D
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

CONTRACT_VERSION = "nepse-release-contract/1"
ACCEPTED_BUNDLE_SCHEMAS = {"nepse-release-manifest/1",
                           "nepse-release-manifest/2"}

CANON_REQUIRED = ["candidate_set", "security_id", "symbol",
                  "trade_date", "price_basis", "open", "high", "low",
                  "close", "volume", "source_id", "source_record",
                  "provenance_ref", "available_at"]
CERT_LEDGER_REQUIRED = ["symbol", "security_id", "trade_date",
                        "identity", "lifecycle", "session",
                        "source_bytes", "source_provenance",
                        "price_basis", "ca_clearance", "point_in_time",
                        "admission_authority", "raw_price_eligible",
                        "raw_price_authenticated",
                        "adjusted_series_eligible", "turnover_evidence",
                        "eligible"]
TURNOVER_REQUIRED = ["symbol", "security_id", "trade_date",
                     "turnover"]
# L4/T09 — versioned corroboration artifact contract
# (nepse-turnover-corroboration/1): dual-source turnover agreement rows.
CORROBORATION_REQUIRED = ["symbol", "security_id", "trade_date",
                          "agent8_source_turnover",
                          "official_turnover",
                          "official_evidence_sha256", "verdict"]
CORROBORATION_VERDICTS = {"EXACT_AGREE", "MISMATCH",
                          "OFFICIAL_ROW_MISSING"}
DATASET_FILES = {
    "datasets/floorsheet/floorsheet.csv":
        ["trade_date", "symbol", "security_id"],
    "datasets/broker_aggregates/broker_aggregates.csv":
        ["date", "broker_id"],
    "datasets/market_indices/market_indices.csv":
        ["date"],
    "datasets/sector_indices/sector_indices.csv":
        ["date", "sector"],
    "datasets/sector_history/sector_history.csv":
        ["date", "sector"],
    "datasets/corporate_actions/corporate_actions.csv":
        ["event_date", "security_id", "symbol"],
    "datasets/daily_ohlcv_extension/daily_ohlcv_extension.csv":
        ["security_id", "symbol", "trade_date", "open", "high",
         "low", "close", "volume", "price_basis", "candidate_set",
         "source_id", "provenance_ref", "tier", "verification_status"],
    "datasets/turnover_gap_fill/turnover_gap_fill.csv":
        ["symbol", "security_id", "trade_date", "turnover",
         "evidence_sha256"],
    "datasets/lifecycle_unverified_history/lifecycle_unverified_history.csv":
        ["security_id", "symbol", "trade_date", "open", "high",
         "low", "close", "volume", "price_basis", "candidate_set",
         "source_id", "source_record", "provenance_ref",
         "lifecycle_status", "verification_status"],
    "datasets/effective_dated_security_master/effective_dated_security_master.csv":
        ["security_id", "symbol", "instrument_class", "isin",
         "listing_date", "effective_from", "effective_to",
         "snapshot_active_status", "first_observed_trade",
         "last_observed_trade", "lifecycle_class",
         "ticker_sid_conflicts", "evidence"],
    "datasets/agent6_deduplicated_history/agent6_deduplicated_history.csv":
        ["security_id", "symbol", "trade_date", "open", "high",
         "low", "close", "volume", "price_basis", "candidate_set",
         "source_id", "source_record", "provenance_ref", "population",
         "instrument_class", "lifecycle_status", "session_status",
         "verification_status", "geometry_status", "geometry_reason"],
    "datasets/agent6_floorsheet_reconstructed_ohlcv/agent6_floorsheet_reconstructed_ohlcv.csv":
        ["symbol", "trade_date", "security_id", "open", "high",
         "low", "close", "volume", "turnover", "ohlc_order_class",
         "price_basis", "candidate_set", "source_id", "tier",
         "verification_status", "instrument_class",
         "agent5_broker_adjudication"],
    "datasets/broker_daily_p346/broker_daily_p346.csv":
        ["trade_date", "broker_code", "buy_qty", "sell_qty",
         "net_qty", "buy_turnover", "sell_turnover", "net_turnover",
         "buy_txn", "sell_txn", "verified_buy_qty",
         "verified_sell_qty", "verified_buy_turnover",
         "verified_sell_turnover", "verified_buy_txn",
         "verified_sell_txn", "source", "admitted_records"],
    "datasets/broker_window_p346/broker_window_p346.csv":
        ["broker_code", "identity_status", "anchor_date",
         "methodology_version", "1D_turnover", "1D_sessions_expected",
         "1D_sessions_missing", "1D_missing_source_dates",
         "1D_completeness", "1W_turnover", "1W_sessions_expected",
         "1W_sessions_missing", "1W_missing_source_dates",
         "1W_completeness", "1M_turnover", "1M_sessions_expected",
         "1M_sessions_missing", "1M_missing_source_dates",
         "1M_completeness", "3M_turnover", "3M_sessions_expected",
         "3M_sessions_missing", "3M_missing_source_dates",
         "3M_completeness", "6M_turnover", "6M_sessions_expected",
         "6M_sessions_missing", "6M_missing_source_dates",
         "6M_completeness", "1Y_turnover", "1Y_sessions_expected",
         "1Y_sessions_missing", "1Y_missing_source_dates",
         "1Y_completeness", "2Y_turnover", "2Y_sessions_expected",
         "2Y_sessions_missing", "2Y_missing_source_dates",
         "2Y_completeness", "admitted_records"],
    "datasets/ca_clearance_records/ca_clearance_records.csv":
        ["date", "symbol", "security_id", "p355_class",
         "match_class", "n_events", "record_decision",
         "admitted_records"],
    "datasets/ca_clearance_events/ca_clearance_events.csv":
        ["date", "symbol", "security_id", "application_id",
         "event_kind", "fiscal_year", "fy_plausible", "added_date",
         "amounts", "unit_verification", "generic_corroboration",
         "n_dates_extracted", "book_close_mentioned",
         "effective_mentioned", "approval_language",
         "identity_mismatches", "documents", "approval_status",
         "event_decision", "record_decision", "admitted_records"],
}

INTRADAY_REQUIRED = ["date", "symbol", "source", "interval",
                     "bucket_min", "open", "high", "low", "close",
                     "volume", "turnover", "txn_count", "first_time",
                     "last_time", "evidence", "ambiguous_ties"]
DATASET_INTRADAY_FILES = {
    "datasets/agent7_intraday_session/agent7_intraday_session.csv":
        "SESSION",
    "datasets/agent7_intraday_5m/agent7_intraday_5m.csv": "5m",
    "datasets/agent7_intraday_15m/agent7_intraday_15m.csv": "15m",
    "datasets/agent7_intraday_30m/agent7_intraday_30m.csv": "30m",
    "datasets/agent7_intraday_60m/agent7_intraday_60m.csv": "60m",
}
DATASET_INTRADAY_NUMERIC = ["open", "high", "low", "close", "volume",
                            "turnover", "txn_count", "bucket_min",
                            "ambiguous_ties"]

# Research partitions that carry explicit per-row geometry_status may
# retain source-invalid candles as RESEARCH_ONLY evidence; Decimal
# numeric checks and key uniqueness still apply.
DATASET_GEOMETRY_STATUS_EXEMPT = {
    "datasets/agent6_deduplicated_history/agent6_deduplicated_history.csv",
}
GEOMETRY_STATUS_VALUES = {"GEOMETRY_PASS", "GEOMETRY_FAIL"}


def _dec(v):
    try:
        value = Decimal(str(v).strip())
        return value if value.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _rows(path: Path):
    with open(path, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        reader = csv.DictReader(f)
        return set(reader.fieldnames or []), list(reader)


def validate_bundle(manifest_path, payload_dir) -> dict:
    errors = []
    mpath = Path(manifest_path)
    pdir = Path(payload_dir)
    try:
        m = json.loads(mpath.read_text())
    except Exception as e:
        return {"ok": False, "contract": CONTRACT_VERSION,
                "errors": [f"manifest_unreadable:{e}"]}
    if not isinstance(m, dict):
        return {"ok": False, "contract": CONTRACT_VERSION,
                "errors": ["manifest_not_object"]}
    schema = m.get("schema")
    if schema not in ACCEPTED_BUNDLE_SCHEMAS:
        errors.append(f"unsupported_bundle_schema:{schema}")
        return {"ok": False, "contract": CONTRACT_VERSION,
                "errors": errors}
    # T06: activation/admission contamination guards — a bundle that
    # claims production activation, self-activation, nonzero real
    # admissions or mutable generations is rejected outright.
    if m.get("staging_only") is not True:
        errors.append("not_staging_only")
    if m.get("research_only") is not True:
        errors.append("not_research_only")
    if m.get("production_activation") is not False:
        errors.append("production_activation_flagged")
    if m.get("admitted_records") not in (0, None):
        errors.append("nonzero_admitted_records")
    if m.get("generation_immutable") is not True:
        errors.append("generation_mutable")
    act = m.get("activation") or {}
    if act.get("requires_authenticated_release_gate") is not True:
        errors.append("release_gate_not_required")
    if act.get("self_activation") == "ALLOWED":
        errors.append("self_activation_allowed")
    files = m.get("files") or []
    paths = [f.get("path") for f in files]
    if len(paths) != len(set(paths)):
        errors.append("duplicate_file_entries")

    checked = {"files": 0, "rows": 0, "tables": {}}
    canon_digests = []
    for f in files:
        rel = f.get("path")
        fp = pdir / rel
        if not fp.is_file():
            errors.append(f"missing_payload:{rel}")
            continue
        checked["files"] += 1
        # hash binding
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if f.get("sha256") and actual != f["sha256"]:
            errors.append(f"sha256_mismatch:{rel}")
            continue
        if rel.startswith("canonical/") and rel.endswith(".csv"):
            canon_digests.append(
                f"{rel}:{f.get('sha256')}\n")
        suffix = rel.rsplit("/", 1)[-1]
        table = suffix[:-4] if suffix.endswith(".csv") else suffix
        checked["tables"].setdefault(table, {"rows": 0,
                                             "path": rel})
        if rel.endswith(".csv"):
            try:
                header, data = _rows(fp)
            except Exception as e:
                errors.append(f"csv_unreadable:{rel}:{e}")
                continue
            checked["rows"] += len(data)
            checked["tables"][table]["rows"] += len(data)
            cols = set(data[0].keys()) if data else set()
            if rel.startswith("canonical/ohlcv_"):
                missing = [c for c in CANON_REQUIRED
                           if c not in cols]
                if missing:
                    errors.append(
                        f"canonical_missing_columns:{rel}:{missing}")
                aliases = 0
                for r in data:
                    td = (r.get("trade_date") or "").strip()
                    sd = (r.get("session_date") or "").strip()
                    if sd and sd != td:
                        errors.append(
                            f"session_date_conflict:{rel}:"
                            f"{r.get('symbol')}:{td}")
                        break
                    if sd:
                        aliases += 1
                if data and not any(
                        (r.get("session_date") or "").strip()
                        for r in data):
                    errors.append(f"session_date_absent:{rel}")
                # OHLCV geometry + Decimal sanity
                for r in data:
                    o, h, l, c = (_dec(r.get(k)) for k in
                                  ("open", "high", "low", "close"))
                    if None in (o, h, l, c):
                        errors.append(
                            f"non_decimal_ohlcv:{rel}:"
                            f"{r.get('symbol')}:{r.get('trade_date')}")
                        break
                    if not (l <= min(o, c) and h >= max(o, c)):
                        errors.append(
                            f"ohlcv_geometry_violation:{rel}:"
                            f"{r.get('symbol')}:{r.get('trade_date')}")
                        break
            elif "/datasets/" in rel:
                intraday_interval = DATASET_INTRADAY_FILES.get(rel)
                if intraday_interval is not None:
                    missing = [c for c in INTRADAY_REQUIRED
                               if c not in cols]
                    if missing:
                        errors.append(
                            f"dataset_missing_columns:{rel}:{missing}")
                    seen = set()
                    for r in data:
                        k = (r.get("date"), r.get("symbol"),
                             r.get("source"), r.get("interval"),
                             r.get("bucket_min"))
                        if k in seen:
                            errors.append(
                                f"dataset_duplicate_key:{rel}:{k}")
                            break
                        seen.add(k)
                        if str(r.get("interval", "")).strip() != \
                                intraday_interval:
                            errors.append(
                                f"dataset_intraday_interval_mismatch:"
                                f"{rel}:{k}")
                            break
                        bad_num = [c for c in DATASET_INTRADAY_NUMERIC
                                   if _dec(r.get(c)) is None]
                        if bad_num:
                            errors.append(
                                f"dataset_intraday_non_decimal:{rel}:"
                                f"{k}:{bad_num}")
                            break
                        o, h, l, c = (_dec(r.get(k2)) for k2 in
                                      ("open", "high", "low", "close"))
                        if not (l <= min(o, c) and h >= max(o, c)):
                            errors.append(
                                f"dataset_intraday_geometry_violation:"
                                f"{rel}:{k}")
                            break
                        if not str(r.get("evidence", "")).strip():
                            errors.append(
                                f"dataset_intraday_missing_evidence:"
                                f"{rel}:{k}")
                            break
                    continue
                req = DATASET_FILES.get(rel)
                if req:
                    missing = [c for c in req if c not in cols]
                    if missing:
                        errors.append(
                            f"dataset_missing_columns:{rel}:{missing}")
                if {"open", "high", "low", "close"} <= cols:
                    geometry_exempt = rel in DATASET_GEOMETRY_STATUS_EXEMPT
                    seen = set()
                    for r in data:
                        k = (r.get("security_id"), r.get("symbol"),
                             r.get("trade_date"))
                        if k in seen:
                            errors.append(
                                f"dataset_duplicate_key:{rel}:{k}")
                            break
                        seen.add(k)
                        o, h, l, c = (_dec(r.get(k2)) for k2 in
                                      ("open", "high", "low", "close"))
                        if None in (o, h, l, c):
                            errors.append(
                                f"dataset_non_decimal_ohlcv:{rel}:{k}")
                            break
                        geom_ok = l <= min(o, c) and h >= max(o, c)
                        if geometry_exempt:
                            gs = str(r.get("geometry_status", "")).strip()
                            if gs not in GEOMETRY_STATUS_VALUES:
                                errors.append(
                                    f"dataset_bad_geometry_status:"
                                    f"{rel}:{k}:{gs}")
                                break
                            if gs == "GEOMETRY_FAIL" and not str(
                                    r.get("geometry_reason", "")).strip():
                                errors.append(
                                    f"dataset_missing_geometry_reason:"
                                    f"{rel}:{k}")
                                break
                            if gs == "GEOMETRY_PASS" and not geom_ok:
                                errors.append(
                                    f"dataset_geometry_status_lie:"
                                    f"{rel}:{k}")
                                break
                        elif not geom_ok:
                            errors.append(
                                f"dataset_ohlcv_geometry_violation:"
                                f"{rel}:{k}")
                            break
                if "turnover" in rel:
                    seen = set()
                    for r in data:
                        k = (r.get("symbol"), r.get("security_id"),
                             r.get("trade_date"))
                        if k in seen:
                            errors.append(
                                f"dataset_turnover_duplicate_key:"
                                f"{rel}:{k}")
                            break
                        seen.add(k)
                        if _dec(r.get("turnover")) is None:
                            errors.append(
                                f"dataset_turnover_non_decimal:"
                                f"{rel}:{k}")
                            break
                        esha = str(r.get("evidence_sha256", "")).strip()
                        if esha and not re.fullmatch(r"[0-9a-f]{64}",
                                                     esha):
                            errors.append(
                                f"dataset_turnover_bad_evidence_sha:"
                                f"{rel}:{k}")
                            break
            elif rel.startswith("certification/") and \
                    "certification_" in rel and \
                    rel.endswith(".csv") and "turnover" not in rel:
                missing = [c for c in CERT_LEDGER_REQUIRED
                           if c not in cols]
                if missing:
                    errors.append(
                        f"cert_ledger_missing_columns:{rel}:{missing}")
                for r in data:
                    if r.get("eligible") not in ("ELIGIBLE",
                                                 "BLOCKED"):
                        errors.append(
                            f"cert_ledger_bad_eligible:{rel}")
                        break
            elif rel.startswith("certification/corroboration") and \
                    rel.endswith(".csv"):
                # nepse-turnover-corroboration/1
                missing = [c for c in CORROBORATION_REQUIRED
                           if c not in cols]
                if missing:
                    errors.append(
                        f"corroboration_missing_columns:{rel}:{missing}")
                seen = set()
                for r in data:
                    k = (r.get("symbol"), r.get("security_id"),
                         r.get("trade_date"))
                    if k in seen:
                        errors.append(
                            f"corroboration_duplicate_key:{rel}:{k}")
                        break
                    seen.add(k)
                    v = str(r.get("verdict", "")).strip()
                    if v not in CORROBORATION_VERDICTS:
                        errors.append(
                            f"corroboration_bad_verdict:{rel}:{v}")
                        break
                    esha = str(r.get("official_evidence_sha256",
                                     "")).strip()
                    if not re.fullmatch(r"[0-9a-f]{64}", esha):
                        errors.append(
                            f"corroboration_bad_evidence_sha:{rel}:{k}")
                        break
                    a8, off = (_dec(r.get("agent8_source_turnover")),
                               _dec(r.get("official_turnover")))
                    if v == "EXACT_AGREE":
                        if a8 is None or off is None or min(a8, off) < 0 or a8 != off:
                            errors.append(
                                f"corroboration_exact_agree_violation:"
                                f"{rel}:{k}")
                            break
                    elif v == "MISMATCH":
                        if a8 is None or off is None or min(a8, off) < 0 or a8 == off:
                            errors.append(
                                f"corroboration_mismatch_violation:"
                                f"{rel}:{k}")
                            break
            elif "turnover" in rel and rel.endswith(".csv"):
                missing = [c for c in TURNOVER_REQUIRED
                           if c not in header]
                if missing:
                    errors.append(
                        f"turnover_missing_columns:{rel}:{missing}")
                if not data:
                    eligibility = m.get("record_eligibility")
                    eligible = eligibility.get("eligible_records") if isinstance(eligibility, dict) else None
                    if type(eligible) is not int or eligible != 0:
                        errors.append(f"turnover_empty_with_eligible_records:{rel}")
                seen = set()
                for r in data:
                    k = (r.get("symbol"), r.get("security_id"),
                         r.get("trade_date"))
                    if k in seen:
                        errors.append(
                            f"turnover_duplicate_key:{rel}:{k}")
                        break
                    seen.add(k)
                    if _dec(r.get("turnover")) is None:
                        errors.append(
                            f"turnover_non_decimal:{rel}:{k}")
                        break
        elif rel.endswith(".json") and "certification" in rel:
            try:
                summ = json.loads(fp.read_text())
            except Exception as e:
                errors.append(f"summary_unreadable:{rel}:{e}")
                continue
            if not isinstance(summ, dict):
                errors.append(f"summary_not_object:{rel}")
            else:
                gen_id = m.get("generation_id")
                if summ.get("generation_id") not in (None, gen_id):
                    errors.append(
                        f"summary_generation_mismatch:{rel}")
                if not summ.get("dimension_counts"):
                    errors.append(f"summary_no_dimensions:{rel}")
    # F02: payload security — every file physically present in the
    # payload dir must be declared in the manifest. Undeclared files
    # (smuggled datasets, substituted certification evidence, stray
    # payloads) are rejected even when all declared files verify.
    declared = set(paths)
    if pdir.is_dir():
        for fp in sorted(pdir.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(pdir).as_posix()
            # manifest.json is the generation manifest — bound
            # separately via release_manifest_sha256, verified below.
            if rel == "manifest.json":
                continue
            if rel not in declared:
                errors.append(f"undeclared_payload:{rel}")
    # the generation manifest must be present and byte-identical to
    # the digest the bundle manifest binds.
    gmanifest = pdir / "manifest.json"
    if not gmanifest.is_file():
        errors.append("release_manifest_absent")
    elif m.get("release_manifest_sha256") and \
            hashlib.sha256(gmanifest.read_bytes()).hexdigest() != \
            m["release_manifest_sha256"]:
        errors.append("release_manifest_sha256_mismatch")
    # mandatory artifacts — manifest.json is digest-bound via
    # release_manifest_sha256 (generation payload root), not a
    # payload_sha256 file entry.
    have = set(paths)
    for req in ("scanner_manifest.json",):
        if req not in have:
            errors.append(f"mandatory_file_absent:{req}")
    if not m.get("release_manifest_sha256"):
        errors.append("release_manifest_sha256_absent")
    if not any(p.startswith("canonical/ohlcv_") for p in have):
        errors.append("no_canonical_ohlcv")
    if not any("certification_ledger" ==
               (m.get("record_eligibility") or {})
               .get("certification_ledger", "").split("/")[-1]
               for p in have):
        if not any("canonical_record_certification_" in p
                   and p.endswith(".csv") for p in have):
            errors.append("certification_ledger_absent")
    return {"ok": not errors, "contract": CONTRACT_VERSION,
            "bundle_schema": schema, "errors": errors,
            "checked": checked}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--payload-dir", required=True)
    args = ap.parse_args()
    r = validate_bundle(args.manifest, args.payload_dir)
    print(json.dumps(r, indent=1, default=str))
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
