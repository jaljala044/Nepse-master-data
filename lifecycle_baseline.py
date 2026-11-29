"""Fail-closed validator for the pinned PR #469 lifecycle baseline.

This module verifies preserved upstream registers and raw-evidence indexes. It
never admits records, mutates sources, or treats secondary evidence as
exchange-primary certification.
"""
import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from master_admission import read_csv, source_bytes

ARTIFACTS = (
    "lifecycle", "sessions", "events",
    "classification_parsed", "classification_sha256sums", "classification_capture_report",
    "chukul_sha256sums", "chukul_capture_report",
    "price_volume_sha256sums", "price_volume_capture_report",
    "holiday_api_audit",
)
LIFECYCLE_FIELDS = {
    "security_id", "symbol", "instrument_type", "valid_from", "valid_to",
    "target_in_scope", "valid_from_evidence_status", "valid_from_evidence_uri",
    "valid_from_evidence_note",
}
SESSION_FIELDS = {
    "date", "status", "source_id", "evidence_uri", "raw_evidence_sha256",
    "published_at", "retrieved_at_utc", "verified_at_utc", "scope", "notes",
}
EVENT_FIELDS = {
    "event_id", "security_id", "symbol", "event_type", "event_date",
    "evidence_tier", "source_url", "source_label", "review_status", "notes",
}
LIFECYCLE_STATUSES = {
    "unverified", "verified_primary_notice", "verified_secondary_notice",
    "verified_secondary_first_trade_archive_match",
}
SESSION_STATUSES = {
    "project_accepted_open", "verified_open", "verified_closed",
    "verified_exceptional_open", "verified_exceptional_closed",
}
VERIFIED_OPEN_STATUSES = {"verified_open", "verified_exceptional_open"}
EVENT_TYPES = {
    "merger_joint_operations_start", "post_merger_shares_listed",
    "post_merger_shares_listed_and_trading_released", "original_listing_date",
    "first_executed_trade", "exchange_reported_trading_start_reference",
}
EVENT_TIERS = {
    "primary_nepse_notice", "secondary_notice", "secondary_nepse_listing_report",
    "secondary_company_metadata", "secondary_market_data_archive",
}
REVIEW_STATUSES = {
    "primary_notice_verified", "corroborated_not_exchange_primary",
    "secondary_metadata_only", "primary_exchange_reference_verified",
}
HEX64 = re.compile(r"[0-9a-f]{64}")
SYMBOL = re.compile(r"[A-Z0-9]+")


def _day(value, field="date"):
    if not isinstance(value, str) or not value:
        raise ValueError(f"missing_{field}")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid_{field}") from None
    if parsed.isoformat() != value:
        raise ValueError(f"noncanonical_{field}")
    return parsed


def _timestamp(value, field):
    if not isinstance(value, str) or not value:
        raise ValueError(f"missing_{field}")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        raise ValueError(f"invalid_{field}") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"naive_{field}")
    return parsed


def _fields(rows, expected, name, errors):
    if not rows:
        return
    if set(rows[0]) != expected:
        errors.append(f"{name}_fields_mismatch")


def _count_errors(counter, expected, name, errors):
    if dict(counter) != expected:
        errors.append(f"{name}_counts_mismatch")


def _sha256sums(data, errors, name):
    result = {}
    for line in data.decode("utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not HEX64.fullmatch(parts[0]):
            errors.append(f"{name}_malformed_line")
            continue
        filename = parts[1].strip()
        if filename in result:
            errors.append(f"{name}_duplicate_path_{filename}")
            continue
        result[filename] = parts[0]
    return result


def _json(data, errors, name):
    try:
        return json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        errors.append(f"{name}_invalid_json")
        return None


def _safe_relative_path(path):
    return bool(path) and ".." not in Path(path).parts and not path.startswith("/")


def _check_indexed_capture(report, sums, errors, name, list_key, count):
    if not isinstance(report, dict):
        errors.append(f"{name}_report_not_object")
        return
    for key in ("calendar_claims_promoted", "canonical_promotion_allowed"):
        if report.get(key) is not False:
            errors.append(f"{name}_{key}_not_false")
    if report.get("retrieved_at_utc"):
        try:
            _timestamp(report.get("retrieved_at_utc"), f"{name}_retrieved_at_utc")
        except ValueError as exc:
            errors.append(f"{name}_{exc}")
    else:
        errors.append(f"{name}_missing_retrieved_at_utc")
    items = report.get(list_key)
    if not isinstance(items, list):
        errors.append(f"{name}_{list_key}_missing")
        return
    if len(items) != count:
        errors.append(f"{name}_{list_key}_count_mismatch")
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{name}_item_{i}_not_object")
            continue
        filename = item.get("filename")
        digest = item.get("response_sha256")
        if not isinstance(filename, str) or not isinstance(digest, str):
            errors.append(f"{name}_item_{i}_identity_invalid")
            continue
        if item.get("http_status") != 200 or item.get("origin_verified") is not True:
            errors.append(f"{name}_item_{i}_request_not_verified")
        if not HEX64.fullmatch(digest) or sums.get(filename) != digest:
            errors.append(f"{name}_item_{i}_sha256_mismatch")
        if not _safe_relative_path(filename):
            errors.append(f"{name}_item_{i}_unsafe_filename")
        if type(item.get("response_bytes")) is not int or item["response_bytes"] <= 0:
            errors.append(f"{name}_item_{i}_empty_response")


def load_manifest(path):
    manifest = json.loads(Path(path).read_text())
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported baseline schema")
    upstream = manifest.get("upstream", {})
    artifacts = manifest.get("artifacts", {})
    if set(artifacts) != set(ARTIFACTS):
        raise ValueError("baseline artifact set mismatch")
    for entry in artifacts.values():
        if entry.get("commit") != upstream.get("head_commit") or entry.get("repository") != upstream.get("repository"):
            raise ValueError("artifact provenance does not match pinned upstream head")
    return manifest


def load_raw(root, manifest):
    return {name: source_bytes(root, manifest["artifacts"][name]) for name in ARTIFACTS}


def validate(manifest_path, root=Path(".")):
    manifest = load_manifest(manifest_path)
    raw = load_raw(Path(root), manifest)
    errors = []
    expected = manifest.get("expected", {})

    lifecycle = read_csv(raw["lifecycle"])
    sessions = read_csv(raw["sessions"])
    events = read_csv(raw["events"])
    classification = _json(raw["classification_parsed"], errors, "classification_parsed")
    chukul_report = _json(raw["chukul_capture_report"], errors, "chukul_capture_report")
    price_report = _json(raw["price_volume_capture_report"], errors, "price_volume_capture_report")
    holiday_audit = _json(raw["holiday_api_audit"], errors, "holiday_api_audit")
    classification_report = _json(raw["classification_capture_report"], errors, "classification_capture_report")

    _fields(lifecycle, LIFECYCLE_FIELDS, "lifecycle", errors)
    _fields(sessions, SESSION_FIELDS, "sessions", errors)
    _fields(events, EVENT_FIELDS, "events", errors)

    if len(lifecycle) != expected.get("lifecycle_rows"):
        errors.append("lifecycle_rows_count_mismatch")
    _count_errors(Counter(r.get("valid_from_evidence_status") for r in lifecycle), expected.get("lifecycle_status_counts", {}), "lifecycle_status", errors)

    life_by_id = {}
    life_by_symbol = {}
    for i, row in enumerate(lifecycle):
        symbol = row.get("symbol", "")
        status = row.get("valid_from_evidence_status", "")
        try:
            if not row.get("security_id", "").isdigit():
                raise ValueError("security_id_not_numeric")
            if not SYMBOL.fullmatch(symbol):
                raise ValueError("invalid_symbol")
            if row.get("instrument_type") != "equity" or row.get("target_in_scope") != "true":
                raise ValueError("invalid_scope")
            if status not in LIFECYCLE_STATUSES:
                raise ValueError("unknown_lifecycle_status")
            start = _day(row["valid_from"], "valid_from") if row["valid_from"] else None
            end = _day(row["valid_to"], "valid_to") if row["valid_to"] else None
            if status == "unverified":
                if start or row.get("valid_from_evidence_uri"):
                    raise ValueError("unverified_row_has_date_or_uri")
            else:
                if start is None or not row.get("valid_from_evidence_uri") or not row.get("valid_from_evidence_note"):
                    raise ValueError("verified_row_missing_evidence")
                if not row["valid_from_evidence_uri"].startswith(("http://", "https://")):
                    raise ValueError("evidence_uri_not_url")
            if start and end and end < start:
                raise ValueError("reversed_validity_interval")
        except (KeyError, ValueError):
            errors.append(f"lifecycle_row_{i}_{symbol or 'unknown'}_invalid")
            continue
        if row["security_id"] in life_by_id or symbol in life_by_symbol:
            errors.append(f"lifecycle_duplicate_{symbol}")
        else:
            life_by_id[row["security_id"]] = row
            life_by_symbol[symbol] = row

    if len(life_by_id) != expected.get("lifecycle_rows") or len(life_by_symbol) != expected.get("lifecycle_rows"):
        errors.append("lifecycle_identity_set_incomplete")

    if len(sessions) != expected.get("calendar_rows"):
        errors.append("calendar_rows_count_mismatch")
    _count_errors(Counter(r.get("status") for r in sessions), expected.get("calendar_status_counts", {}), "calendar_status", errors)

    calendar = {}
    price_days = {}
    holiday_years = {}
    if isinstance(price_report, dict):
        price_days = {d.get("business_date"): d for d in price_report.get("day_reports", []) if isinstance(d, dict)}
    if isinstance(holiday_audit, dict):
        holiday_years = {y.get("year"): y for y in holiday_audit.get("years", []) if isinstance(y, dict)}

    for i, row in enumerate(sessions):
        day_value = row.get("date", "")
        status = row.get("status", "")
        try:
            day = _day(day_value, "calendar_date")
            if status not in SESSION_STATUSES:
                raise ValueError("unknown_session_status")
            if day_value in calendar:
                raise ValueError("duplicate_calendar_date")
            calendar[day_value] = row
            if status == "project_accepted_open":
                if row.get("scope") != "project_baseline" or row.get("raw_evidence_sha256") or row.get("retrieved_at_utc") or row.get("verified_at_utc"):
                    raise ValueError("project_baseline_has_verified_fields")
            else:
                if row.get("scope") != "all_securities":
                    raise ValueError("verified_row_scope_mismatch")
                if not HEX64.fullmatch(row.get("raw_evidence_sha256", "")):
                    raise ValueError("raw_evidence_sha256_invalid")
                retrieved = _timestamp(row.get("retrieved_at_utc"), "retrieved_at_utc")
                verified = _timestamp(row.get("verified_at_utc"), "verified_at_utc")
                if retrieved > verified:
                    raise ValueError("verified_before_retrieved")
            if not row.get("source_id") or not row.get("evidence_uri") or not row.get("notes"):
                raise ValueError("missing_session_evidence_fields")
        except (KeyError, ValueError):
            errors.append(f"session_row_{i}_{day_value or 'unknown'}_invalid")
            continue

        source = row.get("source_id", "")
        if source == "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY":
            report_row = price_days.get(day_value)
            if not report_row or report_row.get("response_sha256") != row.get("raw_evidence_sha256") or report_row.get("http_status") != 200 or report_row.get("origin_verified") is not True:
                errors.append(f"session_price_volume_evidence_mismatch_{day_value}")
            elif status == "verified_open" and (type(report_row.get("row_count")) is not int or report_row.get("row_count", 0) <= 0):
                errors.append(f"session_price_volume_empty_open_{day_value}")
        elif source.startswith("NEPSE_OFFICIAL_HOLIDAY_API_"):
            year_text = source.rsplit("_", 1)[-1]
            audit_year = holiday_years.get(int(year_text)) if year_text.isdigit() else None
            if not audit_year or audit_year.get("sha256") != row.get("raw_evidence_sha256"):
                errors.append(f"session_holiday_evidence_mismatch_{day_value}")
        elif source.startswith("CHUKUL"):
            capture_sha = hashlib.sha256(raw["chukul_capture_report"]).hexdigest()
            if row.get("raw_evidence_sha256") != capture_sha:
                errors.append(f"session_chukul_evidence_mismatch_{day_value}")

    if len(calendar) != len(sessions):
        errors.append("calendar_duplicate_or_invalid_dates")

    if len(events) != expected.get("event_rows"):
        errors.append("event_rows_count_mismatch")
    chukul_sums = _sha256sums(raw["chukul_sha256sums"], errors, "chukul_sha256sums")
    first_trade = 0
    event_ids = set()
    for i, row in enumerate(events):
        symbol = row.get("symbol", "")
        event_id = row.get("event_id", "")
        try:
            if not event_id or event_id in event_ids:
                raise ValueError("duplicate_or_missing_event_id")
            event_ids.add(event_id)
            if not row.get("security_id", "").isdigit() or not SYMBOL.fullmatch(symbol):
                raise ValueError("invalid_event_identity")
            life = life_by_symbol.get(symbol)
            if not life or life.get("security_id") != row.get("security_id"):
                raise ValueError("event_lifecycle_identity_mismatch")
            _day(row.get("event_date", ""), "event_date")
            if row.get("event_type") not in EVENT_TYPES or row.get("evidence_tier") not in EVENT_TIERS or row.get("review_status") not in REVIEW_STATUSES:
                raise ValueError("unknown_event_classification")
            if not row.get("source_url", "").startswith(("http://", "https://")) or not row.get("source_label") or not row.get("notes"):
                raise ValueError("missing_event_provenance")
            if row.get("event_type") == "first_executed_trade":
                if life.get("valid_from") != row.get("event_date"):
                    raise ValueError("first_trade_date_mismatch")
                if row.get("review_status") == "primary_notice_verified" and life.get("valid_from_evidence_status") != "verified_primary_notice":
                    raise ValueError("primary_event_lifecycle_status_mismatch")
                if row.get("review_status") == "corroborated_not_exchange_primary" and life.get("valid_from_evidence_status") not in {"verified_primary_notice", "verified_secondary_notice", "verified_secondary_first_trade_archive_match"}:
                    raise ValueError("secondary_event_lifecycle_status_mismatch")
                if row.get("evidence_tier") == "secondary_market_data_archive":
                    payload = re.search(r"SHA-256 ([0-9a-f]{64})", row.get("notes", ""))
                    if not payload or chukul_sums.get(f"symbols/{symbol}.json") != payload.group(1):
                        raise ValueError("archive_event_payload_hash_mismatch")
                if calendar.get(row.get("event_date", ""), {}).get("status") not in VERIFIED_OPEN_STATUSES:
                    raise ValueError("first_trade_session_not_verified_open")
                first_trade += 1
            if row.get("event_type") == "exchange_reported_trading_start_reference":
                if row.get("evidence_tier") != "primary_nepse_notice" or row.get("review_status") != "primary_exchange_reference_verified":
                    raise ValueError("reference_event_classification_mismatch")
                if life.get("valid_from_evidence_status") == "verified_primary_notice" and life.get("valid_from") != row.get("event_date"):
                    raise ValueError("reference_event_trading_start_mismatch")
                if calendar.get(row.get("event_date", ""), {}).get("status") not in VERIFIED_OPEN_STATUSES:
                    raise ValueError("reference_event_session_not_verified_open")
        except (KeyError, ValueError):
            errors.append(f"event_row_{i}_{symbol or event_id or 'unknown'}_invalid")
    if first_trade != expected.get("first_executed_trade_events"):
        errors.append("first_executed_trade_count_mismatch")

    for row in lifecycle:
        if row.get("valid_from_evidence_status") == "unverified" or not row.get("valid_from"):
            continue
        session = calendar.get(row["valid_from"])
        if not session:
            errors.append(f"lifecycle_start_missing_calendar_session_{row['symbol']}")
        elif session.get("status") not in VERIFIED_OPEN_STATUSES:
            errors.append(f"lifecycle_start_not_verified_open_{row['symbol']}")

    if isinstance(classification, list):
        if len(classification) != expected.get("classification_rows"):
            errors.append("classification_rows_count_mismatch")
        cls_by_id = {}
        cls_symbols = set()
        for i, row in enumerate(classification):
            try:
                security_id = str(row["id"])
                symbol = row["symbol"]
                if not security_id.isdigit() or not SYMBOL.fullmatch(symbol) or symbol in cls_symbols or security_id in cls_by_id:
                    raise ValueError("duplicate_or_invalid_identity")
                cls_symbols.add(symbol)
                cls_by_id[security_id] = row
                if row.get("permittedToTrade") != "Y" or row.get("activeStatus") != "A" or (row.get("instrumentType") or {}).get("code") != "EQ":
                    raise ValueError("classification_not_active_equity")
            except (KeyError, TypeError, ValueError):
                errors.append(f"classification_row_{i}_invalid")
        if set(cls_by_id) != set(life_by_id) or cls_symbols != set(life_by_symbol):
            errors.append("classification_lifecycle_identity_mismatch")
        for row in lifecycle:
            cls = cls_by_id.get(row.get("security_id"))
            if not cls or cls.get("symbol") != row.get("symbol"):
                continue
            if row.get("valid_from_evidence_status") == "verified_primary_notice":
                trading_start = str(cls.get("tradingStartDate") or "")[:10]
                if trading_start != row.get("valid_from"):
                    errors.append(f"primary_lifecycle_trading_start_mismatch_{row['symbol']}")
    else:
        errors.append("classification_parsed_not_list")

    classification_sums = _sha256sums(raw["classification_sha256sums"], errors, "classification_sha256sums")
    price_sums = _sha256sums(raw["price_volume_sha256sums"], errors, "price_volume_sha256sums")

    if isinstance(classification_report, dict):
        if classification_report.get("source_id") != "NEPSE_OFFICIAL_SECURITY_CLASSIFICATION":
            errors.append("classification_source_id_mismatch")
        try:
            _timestamp(classification_report.get("retrieved_at_utc"), "classification_retrieved_at_utc")
        except ValueError as exc:
            errors.append(f"classification_{exc}")
        for key in ("calendar_claims_promoted", "canonical_promotion_allowed"):
            if classification_report.get(key) is not False:
                errors.append(f"classification_{key}_not_false")
        if classification_report.get("row_count") != expected.get("classification_rows") or classification_report.get("unique_symbol_count") != expected.get("classification_rows") or classification_report.get("duplicate_symbol_count") != 0 or classification_report.get("request_errors") != []:
            errors.append("classification_capture_report_counts_mismatch")
        pages = classification_report.get("page_reports", [])
        if not isinstance(pages, list):
            pages = []
            errors.append("classification_page_reports_not_list")
        if classification_report.get("pages_captured") != len(pages) or len(pages) != len(classification_sums):
            errors.append("classification_capture_page_count_mismatch")
        for i, page in enumerate(pages):
            filename = page.get("filename")
            if page.get("http_status") != 200 or page.get("origin_verified") is not True or classification_sums.get(filename) != page.get("response_sha256"):
                errors.append(f"classification_page_{i}_evidence_mismatch")
    else:
        errors.append("classification_capture_report_not_object")

    if isinstance(chukul_report, dict):
        if chukul_report.get("source_id") != "CHUKUL_HISTORYDATA_UNADJUSTED":
            errors.append("chukul_source_id_mismatch")
        _check_indexed_capture(chukul_report, chukul_sums, errors, "chukul", "page_reports", expected.get("chukul_symbol_payloads", 0))
        if chukul_report.get("symbol_count") != expected.get("chukul_symbol_payloads") or chukul_report.get("symbols_with_bars") != expected.get("chukul_symbol_payloads"):
            errors.append("chukul_capture_counts_mismatch")
        reports = chukul_report.get("page_reports", [])
        if not isinstance(reports, list):
            reports = []
            errors.append("chukul_page_reports_not_list")
        report_symbols = set()
        for i, page in enumerate(reports):
            symbol = page.get("symbol")
            filename = page.get("filename")
            if symbol in report_symbols or filename != f"symbols/{symbol}.json" or not SYMBOL.fullmatch(symbol or ""):
                errors.append(f"chukul_page_{i}_identity_mismatch")
            report_symbols.add(symbol)
            first = page.get("first_bar_date")
            last = page.get("last_bar_date")
            try:
                if _day(first, "first_bar_date") > _day(last, "last_bar_date"):
                    raise ValueError("reversed_bar_range")
            except (KeyError, ValueError):
                errors.append(f"chukul_page_{i}_bar_dates_invalid")
        if report_symbols != set(life_by_symbol):
            errors.append("chukul_symbol_set_mismatch")
        expected_payload_names = {f"symbols/{symbol}.json" for symbol in life_by_symbol}
        if set(chukul_sums) != expected_payload_names:
            errors.append("chukul_sha256sums_path_set_mismatch")
    else:
        errors.append("chukul_capture_report_not_object")

    if isinstance(price_report, dict):
        if price_report.get("source_id") != "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY":
            errors.append("price_volume_source_id_mismatch")
        _check_indexed_capture(price_report, price_sums, errors, "price_volume", "day_reports", expected.get("price_volume_day_reports", 0))
        if price_report.get("days_captured") != expected.get("price_volume_day_reports") or price_report.get("request_errors") != []:
            errors.append("price_volume_capture_counts_mismatch")
        days = price_report.get("day_reports", [])
        if not isinstance(days, list):
            days = []
            errors.append("price_volume_day_reports_not_list")
        names = set()
        for i, day_report in enumerate(days):
            business_date = day_report.get("business_date") if isinstance(day_report, dict) else None
            filename = day_report.get("filename") if isinstance(day_report, dict) else None
            try:
                _day(business_date, "business_date")
                if filename != f"{business_date}-response-body.bin":
                    raise ValueError("filename_date_mismatch")
            except (KeyError, ValueError):
                errors.append(f"price_volume_day_{i}_invalid")
            names.add(filename)
        if names != set(price_sums):
            errors.append("price_volume_sha256sums_path_set_mismatch")
    else:
        errors.append("price_volume_capture_report_not_object")

    if isinstance(holiday_audit, dict):
        if holiday_audit.get("source_id") != "NEPSE_OFFICIAL_HOLIDAY_API":
            errors.append("holiday_audit_source_id_mismatch")
        summary = holiday_audit.get("summary", {})
        if summary.get("years_captured") != expected.get("holiday_api_years") or summary.get("failed_years") != 0 or summary.get("all_http_200") is not True or summary.get("canonical_promotion_allowed") is not False:
            errors.append("holiday_audit_summary_invalid")
        years = holiday_audit.get("years", [])
        if not isinstance(years, list):
            years = []
            errors.append("holiday_audit_years_not_list")
        if len(years) != expected.get("holiday_api_years"):
            errors.append("holiday_audit_year_count_mismatch")
        for year in years:
            if not isinstance(year, dict):
                errors.append("holiday_audit_year_not_object")
                continue
            source_id = f"NEPSE_OFFICIAL_HOLIDAY_API_{year.get('year')}"
            calendar_hashes = {r.get("raw_evidence_sha256") for r in sessions if r.get("source_id") == source_id and r.get("status") != "project_accepted_open"}
            if year.get("sha256") not in calendar_hashes:
                errors.append(f"holiday_audit_calendar_binding_missing_{year.get('year')}")
    else:
        errors.append("holiday_audit_not_object")

    errors = sorted(set(errors))
    counts = {
        "lifecycle_rows": len(lifecycle),
        "lifecycle_verified": sum(1 for r in lifecycle if r.get("valid_from")),
        "lifecycle_unverified": sum(1 for r in lifecycle if not r.get("valid_from")),
        "calendar_rows": len(sessions),
        "calendar_status": dict(Counter(r.get("status") for r in sessions)),
        "event_rows": len(events),
        "first_executed_trade_events": first_trade,
        "chukul_symbol_payloads": len(chukul_sums),
        "price_volume_day_reports": len(price_days),
        "holiday_api_years": len(holiday_years),
    }
    valid = not errors
    return {
        "baseline_id": manifest.get("baseline_id"),
        "upstream": manifest.get("upstream"),
        "valid": valid,
        "errors": errors,
        "counts": counts,
        "admission": {
            "admitted_records": expected.get("admitted_records", 0),
            "status": "BLOCKED_PENDING_INDEPENDENT_REVIEW" if valid else "BLOCKED_INVALID_BASELINE",
            "reason": "Lifecycle/session evidence validation is necessary but not sufficient for admission; independent release gate remains unimplemented.",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()
    report = validate(args.manifest, args.root)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
