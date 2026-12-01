#!/usr/bin/env python3
"""Export committed master-data evidence as scanner-facing reference artifacts.

The export is deterministic and review-only. It never promotes provisional
identities or corporate-action candidates into admitted production records:
every artifact carries admitted_records=0 and production_activation=false.
Missing canonical sources are reported as unavailable instead of fabricated.
"""
import argparse
import csv
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

BUNDLE_VERSION = "scanner_reference_bundle.v1"
STAMP_DEFAULT = "2026-12-01"

SECURITY_MASTER_CSV = "evidence/security_identity_lifecycle_master_2026-11-29.csv"
CORP_REVIEWED_CSV = "verified/corporate_actions/corporate_actions.csv"
CORP_ZEUTON_CSV = "verified/corporate_actions/corporate_actions_zeuton.csv"
CORP_SUSPECT_CSV = "evidence/corporate_action_suspect_register_2026-11-29.csv"
CORP_SUSPECT_JSON = "evidence/corporate_action_suspect_register_2026-11-29.json"
SEGMENT_JSON = "evidence/segment_eligibility_2026-11-29.json"
SEGMENT_CSV = "evidence/segment_eligibility_2026-11-29.csv"
BROKER_SPOT_JSON = "evidence/broker_summary_spot_verification_2026-11-29.json"
SOURCE_REGISTRY = "manifests/source_registry.csv"
P0_841_INVESTIGATION = "evidence/p0_841_quarantined_ohlcv_investigation_2026-11-30.json"
P0_841_ROWS = "evidence/p0_841_quarantined_ohlcv_rows_2026-11-30.csv"
RELEASE_REQUEST = "evidence/release_gate_request_2026-11-29.json"
RELEASE_APPROVAL = "evidence/release_gate_approval.json"
RELEASE_ADMISSION = "evidence/release_admission_2026-11-29.json"
ADMISSION_MANIFEST = "evidence/authenticated_admission_manifest_2026-12-01.json"
QUARANTINE_MANIFEST = "evidence/quarantine_resolution_manifest_2026-12-01.json"

PRIMARY_SECURITY_TIERS = {"primary_nepse_notice", "primary_cdsc_record"}
AUTHORIZATION_USES = {"security_master_identity", "security_master_valuation", "valuation"}
SECURITY_TIERS = PRIMARY_SECURITY_TIERS | {
    "secondary_notice", "secondary_first_trade_archive_match",
    "historical_archive_inference", "current_snapshot_only", "unverified",
}
SECURITY_STATUSES = {"active", "suspended", "delisted", "inactive", "pending"}
INSTRUMENT_TYPES = {"equity", "mutual_fund", "convertible_debenture",
                    "non_convertible_debenture", "preference_share", "other"}
ARTIFACT_STATUSES = {"ready", "review_only", "quarantined", "unavailable"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def rel(root, path):
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def iso_date(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        d = date.fromisoformat(value)
    except ValueError:
        return None
    return value if d.isoformat() == value else None


def lifecycle_date(value):
    """Return (date_or_None, error_or_None). Empty is absent; malformed nonempty is an error."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    parsed = iso_date(value.strip())
    if parsed is None:
        return None, "malformed_date"
    return parsed, None


def canonical_security_id(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 1 <= value <= 9999999999 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 10:
        n = int(value)
        return value if str(n) == value and n >= 1 else None
    return None


def load_json(path):
    p = Path(path)
    return json.loads(p.read_text()) if p.is_file() else None


def authorized_admissions(root, stamp):
    doc = load_json(Path(root) / "evidence" / f"authenticated_admission_manifest_{stamp}.json")
    if not doc:
        return {}
    if (doc.get("schema_version") != "authenticated_admission_manifest.v1"
            or doc.get("policy_version") != "p150.authorization.v1"
            or doc.get("admitted_records") != 0
            or doc.get("production_activation") is not False):
        return {}
    ads = doc.get("admissions") or []
    if doc.get("authorized_admission_count") != len(ads):
        return {}
    out = {}
    for adm in ads:
        if adm.get("authorization") != "APPROVED" or adm.get("independent_review") is not True:
            continue
        if adm.get("permitted_use") not in AUTHORIZATION_USES:
            continue
        sid = canonical_security_id(adm.get("security_id"))
        symbol = str(adm.get("symbol") or "").strip().upper()
        if sid and symbol:
            out.setdefault((sid, symbol), []).append(adm)
    return out


def admission_covers(adm, valid_from, valid_to):
    interval = adm.get("approved_lifecycle_interval") or {}
    avf, avt = interval.get("valid_from"), interval.get("valid_to")
    if not avf or valid_from < avf:
        return False
    if avt is None:
        return True
    if valid_to is None:
        return False
    return valid_to <= avt


def artifact(root, kind, path, status, record_count=None, notes="", schema_version="1.0"):
    p = Path(root) / path
    out = {
        "kind": kind,
        "path": path,
        "status": status,
        "schema_version": schema_version,
        "sha256": sha256_file(p) if p.is_file() else None,
        "record_count": record_count,
        "notes": notes,
    }
    return out


def security_tier(status, uri):
    if status == "verified_primary_notice":
        host = ""
        if uri:
            host = uri.split("/", 3)[2] if "://" in uri else ""
        if host in {"nepse.com.np", "www.nepse.com.np", "cdsc.com.np", "www.cdsc.com.np"}:
            return "primary_cdsc_record" if "cdsc.com.np" in host else "primary_nepse_notice"
        return "secondary_notice"
    if status == "verified_secondary_first_trade_archive_match":
        return "secondary_first_trade_archive_match"
    if status == "verified_secondary_notice":
        return "secondary_notice"
    if status == "unverified":
        return "unverified"
    return "current_snapshot_only"


def build_security_master(root, stamp):
    rows = read_csv(Path(root) / SECURITY_MASTER_CSV)
    admissions = authorized_admissions(root, stamp)
    records, attributes, rejected, intervals = [], [], [], []
    seen_symbols, seen_ids = {}, {}
    for r in sorted(rows, key=lambda x: x.get("symbol", "")):
        symbol = (r.get("symbol") or "").strip().upper()
        sid = canonical_security_id(r.get("security_id"))
        reasons = []
        if not symbol:
            reasons.append("missing_symbol")
        if sid is None:
            reasons.append("invalid_security_id")
        if symbol in seen_symbols:
            reasons.append("duplicate_symbol")
            seen_symbols[symbol].append(sid)
        else:
            seen_symbols[symbol] = [sid]
        if sid and sid in seen_ids:
            reasons.append("duplicate_security_id")
            seen_ids[sid].append(symbol)
        elif sid:
            seen_ids[sid] = [symbol]
        lvf, lvf_err = lifecycle_date(r.get("lifecycle_valid_from"))
        lvt, lvt_err = lifecycle_date(r.get("lifecycle_valid_to"))
        cts, cts_err = lifecycle_date(r.get("classification_trading_start_date"))
        if lvf_err or lvt_err or cts_err:
            reasons.append("malformed_lifecycle_date")
        valid_from = lvf or cts
        valid_to = lvt
        valid_from_basis = "lifecycle_valid_from" if lvf else ("classification_trading_start_date_unverified" if cts else "")
        if valid_from is None:
            reasons.append("missing_valid_from")
        if valid_to and valid_from and valid_to < valid_from:
            reasons.append("inverted_lifecycle_interval")
        tier = security_tier(r.get("lifecycle_evidence_status", ""), r.get("lifecycle_evidence_uri", ""))
        if r.get("instrument_type", "").lower() not in INSTRUMENT_TYPES:
            reasons.append("invalid_instrument_type")
        if reasons:
            rejected.append({"symbol": symbol, "security_id": r.get("security_id", ""), "reasons": sorted(set(reasons))})
            continue
        covering = [a for a in admissions.get((sid, symbol), []) if admission_covers(a, valid_from, valid_to)]
        authorized = bool(covering)
        verified = authorized and tier in PRIMARY_SECURITY_TIERS
        decision_id = covering[0]["decision_id"] if covering else ""
        permitted_use = covering[0]["permitted_use"] if covering else ""
        evidence_class = ("primary_notice" if tier in PRIMARY_SECURITY_TIERS else
                          "secondary_notice" if tier in {"secondary_notice", "secondary_first_trade_archive_match"} else
                          "unverified" if tier == "unverified" else "current_snapshot_only")
        records.append({
            "security_id": sid,
            "symbol": symbol,
            "instrument_type": (r.get("instrument_type") or "equity").lower(),
            "status": "active" if r.get("permitted_to_trade") == "Y" and r.get("active_status") == "A" else "inactive",
            "valid_from": valid_from,
            "valid_to": valid_to,
            "evidence_id": r.get("lifecycle_evidence_uri") or f"master-export:{stamp}:security_identity_lifecycle_master:{symbol}",
            "evidence_tier": tier,
            "stable_id_verified": verified,
            "effective_date_verified": verified,
        })
        attributes.append({
            "security_id": sid,
            "symbol": symbol,
            "isin": r.get("isin", ""),
            "permitted_to_trade": r.get("permitted_to_trade", ""),
            "active_status": r.get("active_status", ""),
            "classification_trading_start_date": r.get("classification_trading_start_date", ""),
            "lifecycle_valid_from": r.get("lifecycle_valid_from", ""),
            "lifecycle_valid_to": r.get("lifecycle_valid_to", ""),
            "lifecycle_evidence_status": r.get("lifecycle_evidence_status", ""),
            "lifecycle_evidence_uri": r.get("lifecycle_evidence_uri", ""),
            "first_executed_trade_date": r.get("first_executed_trade_date", ""),
            "lifecycle_event_count": r.get("lifecycle_event_count", ""),
            "valid_from_basis": valid_from_basis,
            "identity_evidence_classification": evidence_class,
            "production_authorized": authorized,
            "production_verified": verified,
            "admission_decision_id": decision_id,
            "permitted_use": permitted_use,
            "lifecycle_coverage_status": "review_only_interval",
            "established_first_executed_trade_date": "",
        })
        intervals.append({"security_id": sid, "symbol": symbol, "valid_from": valid_from,
                          "valid_to": valid_to, "evidence_tier": tier})
    # Conflicting effective-dated intervals for the same security identity are rejected.
    by_sid = {}
    for rec in records:
        by_sid.setdefault(rec["security_id"], []).append(rec)
    conflicted = set()
    for sid, recs in by_sid.items():
        if len({r["symbol"] for r in recs}) <= 1:
            continue
        for i, a in enumerate(recs):
            for b in recs[i + 1:]:
                if a["valid_from"] <= (b["valid_to"] or "9999-12-31") and b["valid_from"] <= (a["valid_to"] or "9999-12-31"):
                    conflicted.add(a["symbol"])
                    conflicted.add(b["symbol"])
    if conflicted:
        keep_records = [r for r in records if r["symbol"] not in conflicted]
        keep_attrs = [a for a in attributes if a["symbol"] not in conflicted]
        keep_intervals = [i for i in intervals if i["symbol"] not in conflicted]
        for sym in sorted(conflicted):
            rejected.append({"symbol": sym, "security_id": "", "reasons": ["conflicting_effective_dated_intervals"]})
        records, attributes, intervals = keep_records, keep_attrs, keep_intervals
    return {
        "schema_version": "scanner_security_master.v1",
        "bundle_version": BUNDLE_VERSION,
        "stamp": stamp,
        "status": "review_only",
        "admitted_records": 0,
        "production_activation": False,
        "source_csv": SECURITY_MASTER_CSV,
        "source_csv_sha256": sha256_file(Path(root) / SECURITY_MASTER_CSV),
        "record_count": len(records),
        "rejected_count": len(rejected),
        "rejected_records": rejected,
        "records": records,
        "attributes": attributes,
        "identity_intervals": intervals,
        "notes": "Scanner temporal_registry-compatible fields are in records; master-data attributes are preserved separately. Verification flags are bound only to authenticated admission decisions; evidence tier alone never authorizes production use.",
    }


def resolve_identity(intervals, symbol, on_date):
    if not symbol or not on_date:
        return "", "unresolved_missing_symbol_or_effective_date"
    matches = [i for i in intervals if i.get("symbol") == symbol and i.get("valid_from") and i["valid_from"] <= on_date
               and (i.get("valid_to") is None or on_date <= i["valid_to"])]
    sids = {i.get("security_id") for i in matches if i.get("security_id")}
    if len(sids) > 1:
        return "", "ambiguous_multiple_security_ids"
    if len(sids) == 1:
        return next(iter(sids)), "resolved_effective_dated_unverified"
    return "", "unresolved_no_effective_interval"


def build_corporate_actions(root, stamp, security_master):
    candidates = []
    intervals = security_master.get("identity_intervals", [])
    for path, kind in [(CORP_REVIEWED_CSV, "reviewed_secondary"), (CORP_ZEUTON_CSV, "zeuton_unverified"), (CORP_SUSPECT_CSV, "suspect_register")]:
        src = Path(root) / path
        if not src.is_file():
            continue
        src_sha = sha256_file(src)
        for idx, r in enumerate(read_csv(src)):
            symbol = (r.get("symbol") or "").strip().upper()
            identity_raw = r.get("event_date") if kind != "zeuton_unverified" else ""
            identity_date = iso_date(identity_raw) if identity_raw else None
            sid, identity_status = resolve_identity(intervals, symbol, identity_date)
            identity_fields = {
                "identity_resolution_status": identity_status,
                "identity_as_of_date": identity_date,
                "identity_verified": False,
                "production_authorized": False,
            }
            if kind == "reviewed_secondary":
                ex = iso_date(r.get("event_date"))
                announced = iso_date(r.get("announced_date"))
                candidates.append({
                    "action_id": f"reviewed:{symbol}:{idx}:{r.get('event_type','')}",
                    "security_id": sid,
                    "symbol": symbol,
                    "action_type": (r.get("event_type") or "").lower(),
                    "ex_date": ex,
                    "announced_date": announced,
                    "available_at": None,
                    "announced_at": None,
                    "factor": r.get("price_factor") or None,
                    "quantity_ratio": r.get("quantity_ratio") or None,
                    "subscription_price_npr": r.get("subscription_price_npr") or None,
                    "reference_price_npr": r.get("reference_price_npr") or None,
                    "adjusted_base_npr": r.get("adjusted_base_npr") or None,
                    "source": r.get("source") or "",
                    "notes": r.get("notes") or "",
                    "verification_status": "verified_secondary",
                    "evidence_tier": "secondary_notice",
                    "adjustment_factor_verified": False,
                    "adjustment_eligible": False,
                    "scanner_record_eligible": False,
                    "missing_for_scanner_record": ["timezone_aware_announced_at", "timezone_aware_available_at", "primary_verified_factor"],
                    "ex_date_status": "verified_date" if ex else "missing",
                    "source_path": path,
                    "source_sha256": src_sha,
                    **identity_fields,
                })
            elif kind == "zeuton_unverified":
                detail = r.get("detail_raw") or ""
                bs = r.get("bs_year_label") or ""
                candidates.append({
                    "action_id": f"zeuton:{symbol}:{idx}:{hashlib.sha256((r.get('action_type','')+detail+bs).encode()).hexdigest()[:12]}",
                    "security_id": sid,
                    "symbol": symbol,
                    "action_type": r.get("action_type") or "",
                    "ex_date": None,
                    "announced_date": None,
                    "available_at": None,
                    "announced_at": None,
                    "factor": None,
                    "value": r.get("value") or None,
                    "bs_year_label": bs,
                    "detail_raw": detail,
                    "verification_status": "unverified",
                    "evidence_tier": "unverified",
                    "adjustment_factor_verified": False,
                    "adjustment_eligible": False,
                    "scanner_record_eligible": False,
                    "missing_for_scanner_record": ["gregorian_ex_date", "timezone_aware_announced_at", "timezone_aware_available_at", "primary_verified_factor"],
                    "ex_date_status": "unresolved_nepali_fy_label",
                    "source_path": path,
                    "source_sha256": src_sha,
                    **identity_fields,
                })
            else:
                ex = iso_date(r.get("event_date"))
                candidates.append({
                    "action_id": f"suspect:{symbol}:{idx}",
                    "security_id": sid,
                    "symbol": symbol,
                    "action_type": "unverified_price_discontinuity",
                    "ex_date": ex,
                    "prev_admitted_date": r.get("prev_admitted_date") or None,
                    "announced_date": None,
                    "available_at": None,
                    "announced_at": None,
                    "factor": None,
                    "overnight_return": r.get("overnight_return") or None,
                    "price_ratio_bucket": r.get("price_ratio_bucket") or None,
                    "classification": r.get("classification") or "",
                    "event_tier": r.get("event_tier") or "",
                    "prev_tier": r.get("prev_tier") or "",
                    "verification_status": "unverified",
                    "evidence_tier": "unverified",
                    "adjustment_factor_verified": False,
                    "adjustment_eligible": False,
                    "scanner_record_eligible": False,
                    "missing_for_scanner_record": ["announced_at", "available_at", "action_type", "primary_verified_factor"],
                    "ex_date_status": "verified_date" if ex else "missing",
                    "source_path": path,
                    "source_sha256": src_sha,
                    **identity_fields,
                })
    candidates.sort(key=lambda x: (x["symbol"], x["action_id"]))
    return {
        "schema_version": "scanner_corporate_actions.v1",
        "bundle_version": BUNDLE_VERSION,
        "stamp": stamp,
        "status": "review_only",
        "admitted_records": 0,
        "production_activation": False,
        "candidate_count": len(candidates),
        "scanner_record_count": 0,
        "adjustment_eligible_count": 0,
        "candidates": candidates,
        "notes": "Candidates are normalized for review only. No Gregorian conversion is applied to zeuton BS-year labels and no adjustment factor is used without primary verification.",
    }


def build_quarantine(root):
    files = []
    total = 0
    for p in sorted((Path(root) / "quarantine").glob("ohlcv_quarantined_*.csv")):
        rows = read_csv(p)
        files.append({
            "path": rel(root, p),
            "sha256": sha256_file(p),
            "record_count": len(rows),
            "year": p.stem.rsplit("_", 1)[-1],
        })
        total += len(rows)
    p0_rows = Path(root) / P0_841_ROWS
    p0_inv = Path(root) / P0_841_INVESTIGATION
    p0_count = len(read_csv(p0_rows)) if p0_rows.is_file() else 0
    return {
        "schema_version": "scanner_quarantine_ledger.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "quarantined",
        "partition_files": files,
        "partition_record_count": total,
        "p0_841_quarantined_rows": {
            "path": P0_841_ROWS if p0_rows.is_file() else None,
            "sha256": sha256_file(p0_rows) if p0_rows.is_file() else None,
            "record_count": p0_count,
            "investigation": P0_841_INVESTIGATION if p0_inv.is_file() else None,
            "investigation_sha256": sha256_file(p0_inv) if p0_inv.is_file() else None,
        },
        "notes": "Quarantine partitions are D_QUARANTINED research records; they are not admitted and must not be consumed as verified OHLCV.",
    }


def build_source_rights(root):
    rows = read_csv(Path(root) / SOURCE_REGISTRY)
    entries = []
    for r in rows:
        entries.append({
            "source_id": r.get("source_id", ""),
            "source_name": r.get("source_name", ""),
            "kind": r.get("kind", ""),
            "verification_role": r.get("verification_role", ""),
            "license_status": r.get("license_status", ""),
            "coverage_start": r.get("coverage_start", ""),
            "coverage_end": r.get("coverage_end", ""),
            "sha256_manifest": r.get("sha256_manifest", ""),
            "rights_cleared": False,
            "admission_allowed": False,
        })
    return {
        "schema_version": "scanner_source_rights.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "review_only",
        "source_registry": SOURCE_REGISTRY,
        "source_registry_sha256": sha256_file(Path(root) / SOURCE_REGISTRY),
        "entries": entries,
        "notes": "license_status is preserved verbatim; no source is marked rights-cleared without an explicit approval artifact.",
    }


def build_sector_membership(root):
    rows = read_csv(Path(root) / SOURCE_REGISTRY)
    candidates = []
    for r in rows:
        text = " ".join([r.get("kind", ""), r.get("notes", ""), r.get("source_id", "")]).lower()
        if "sector" in text or r.get("source_id") in {"hf_indices", "samir_indices", "scanner_inputs_derived"}:
            candidates.append({
                "source_id": r.get("source_id", ""),
                "kind": r.get("kind", ""),
                "verification_role": r.get("verification_role", ""),
                "license_status": r.get("license_status", ""),
                "coverage_start": r.get("coverage_start", ""),
                "coverage_end": r.get("coverage_end", ""),
            })
    return {
        "schema_version": "scanner_sector_membership.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "unavailable",
        "reason": "no_canonical_sector_membership_source_in_master_data",
        "candidate_sources": candidates,
        "required_evidence": ["effective_dated_sector_membership", "source_authorization", "independent_review"],
        "notes": "Sector index or rotation summaries are not membership evidence; no assignments are exported.",
    }


def build_broker_identities(root):
    spot = Path(root) / BROKER_SPOT_JSON
    return {
        "schema_version": "scanner_broker_identities.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "unavailable",
        "reason": "no_verified_broker_identity_registry",
        "broker_summary_spot_verification": {
            "path": BROKER_SPOT_JSON if spot.is_file() else None,
            "sha256": sha256_file(spot) if spot.is_file() else None,
        },
        "notes": "Broker codes are execution channels, not verified legal entities. No identity links are exported.",
    }


def build_historical_eligibility(root):
    js = Path(root) / SEGMENT_JSON
    csvp = Path(root) / SEGMENT_CSV
    summary = json.loads(js.read_text()) if js.is_file() else {}
    return {
        "schema_version": "scanner_historical_eligibility.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "review_only",
        "segment_eligibility_json": SEGMENT_JSON if js.is_file() else None,
        "segment_eligibility_json_sha256": sha256_file(js) if js.is_file() else None,
        "segment_eligibility_csv": SEGMENT_CSV if csvp.is_file() else None,
        "segment_eligibility_csv_sha256": sha256_file(csvp) if csvp.is_file() else None,
        "securities": summary.get("securities"),
        "verified_lifecycle": summary.get("verified_lifecycle"),
        "unverified_lifecycle": summary.get("unverified_lifecycle"),
        "notes": "Segment eligibility is a review gate, not independent approval for production backtests.",
    }


def build_release_gate(root):
    paths = [RELEASE_REQUEST, RELEASE_APPROVAL, RELEASE_ADMISSION]
    present = {p: (Path(root) / p).is_file() for p in paths}
    admission = json.loads((Path(root) / RELEASE_ADMISSION).read_text()) if present[RELEASE_ADMISSION] else {}
    return {
        "schema_version": "scanner_release_gate.v1",
        "admitted_records": 0,
        "production_activation": False,
        "status": "review_only",
        "scope": "exception_ledger_tier_a_research_only",
        "canonical_security_master_admission": False,
        "files": {p: {"path": p, "present": present[p], "sha256": sha256_file(Path(root) / p) if present[p] else None} for p in paths},
        "tier_a_research_admitted": admission.get("admitted"),
        "notes": "Release-gate approval covers Tier-A exception-ledger research admission only; it does not admit security-master identities or corporate actions.",
    }


def validate_bundle(bundle, root):
    errors = []
    if bundle.get("admitted_records") != 0:
        errors.append("admitted_records_not_zero")
    if bundle.get("production_activation") is not False:
        errors.append("production_activation_not_false")
    for key in ["security_master", "corporate_actions", "quarantine", "source_rights", "sector_membership", "broker_identities", "historical_eligibility", "release_gate", "authenticated_admission", "quarantine_resolution"]:
        if key not in bundle.get("adapters", {}):
            errors.append(f"missing_adapter:{key}")
    for art in bundle.get("artifacts", []):
        if art.get("status") not in ARTIFACT_STATUSES:
            errors.append(f"bad_artifact_status:{art.get('path')}")
        p = Path(root) / art.get("path", "")
        if not p.is_file():
            errors.append(f"artifact_missing:{art.get('path')}")
        elif art.get("sha256") and sha256_file(p) != art.get("sha256"):
            errors.append(f"artifact_hash_mismatch:{art.get('path')}")
    sm = bundle["adapters"]["security_master"]
    for rec in sm.get("records", []):
        if rec.get("instrument_type") not in INSTRUMENT_TYPES:
            errors.append(f"bad_instrument_type:{rec.get('symbol')}")
        if rec.get("status") not in SECURITY_STATUSES:
            errors.append(f"bad_security_status:{rec.get('symbol')}")
        if rec.get("evidence_tier") not in SECURITY_TIERS:
            errors.append(f"bad_evidence_tier:{rec.get('symbol')}")
        primary = rec.get("evidence_tier") in PRIMARY_SECURITY_TIERS
        attr = next((a for a in sm.get("attributes", []) if a.get("symbol") == rec.get("symbol")), {})
        expected = bool(attr.get("production_verified")) and primary
        if bool(rec.get("stable_id_verified")) != expected or bool(rec.get("effective_date_verified")) != expected:
            errors.append(f"verification_flag_mismatch:{rec.get('symbol')}")
        if expected and (not attr.get("admission_decision_id") or not attr.get("permitted_use")):
            errors.append(f"verification_flag_without_admission:{rec.get('symbol')}")
    for rej in sm.get("rejected_records", []):
        if not rej.get("reasons"):
            errors.append(f"rejected_record_without_reason:{rej.get('symbol')}")
    ca = bundle["adapters"]["corporate_actions"]
    for cand in ca.get("candidates", []):
        if cand.get("adjustment_eligible") is not False or cand.get("adjustment_factor_verified") is not False:
            errors.append(f"corporate_action_adjustment_not_disabled:{cand.get('action_id')}")
        if cand.get("scanner_record_eligible") is not False:
            errors.append(f"corporate_action_scanner_record_unexpected:{cand.get('action_id')}")
        if cand.get("security_id") and cand.get("identity_resolution_status") not in {"resolved_effective_dated_unverified", "resolved_effective_dated_verified"}:
            errors.append(f"corporate_action_unverified_identity_claim:{cand.get('action_id')}")
        if not cand.get("security_id") and cand.get("identity_resolution_status") not in {"unresolved_missing_symbol_or_effective_date", "unresolved_no_effective_interval", "ambiguous_multiple_security_ids"}:
            errors.append(f"corporate_action_missing_identity_status:{cand.get('action_id')}")
    for adm in bundle["adapters"].get("authenticated_admission", {}).get("admissions", []):
        if adm.get("permitted_use") in {"exception_ledger_tier_a_research", "tier_a_exception_ledger_research", "release_gate_tier_a", "research_only"}:
            errors.append(f"research_approval_in_admission_manifest:{adm.get('decision_id')}")
    if errors:
        raise ValueError(";".join(errors))
    return True


def export(root, stamp=STAMP_DEFAULT):
    root = Path(root)
    sm = build_security_master(root, stamp)
    ca = build_corporate_actions(root, stamp, sm)
    quarantine = build_quarantine(root)
    source_rights = build_source_rights(root)
    sector = build_sector_membership(root)
    broker = build_broker_identities(root)
    eligibility = build_historical_eligibility(root)
    release = build_release_gate(root)
    admission_manifest = load_json(Path(root) / "evidence" / f"authenticated_admission_manifest_{stamp}.json")
    quarantine_manifest = load_json(Path(root) / "evidence" / f"quarantine_resolution_manifest_{stamp}.json")
    adapters = {
        "security_master": sm,
        "corporate_actions": ca,
        "quarantine": quarantine,
        "source_rights": source_rights,
        "sector_membership": sector,
        "broker_identities": broker,
        "historical_eligibility": eligibility,
        "release_gate": release,
        "authenticated_admission": admission_manifest or {"status": "unavailable", "admitted_records": 0, "production_activation": False},
        "quarantine_resolution": quarantine_manifest or {"status": "unavailable", "admitted_records": 0, "production_activation": False},
    }
    out_sm = root / "evidence" / f"scanner_security_master_{stamp}.json"
    out_ca = root / "evidence" / f"scanner_corporate_actions_{stamp}.json"
    out_bundle = root / "evidence" / f"scanner_reference_bundle_{stamp}.json"
    out_sm.write_text(json.dumps(sm, indent=2, sort_keys=True) + "\n")
    out_ca.write_text(json.dumps(ca, indent=2, sort_keys=True) + "\n")
    artifacts = [
        artifact(root, "security_master_export", rel(root, out_sm), "review_only", sm["record_count"], "Scanner temporal_registry-compatible security master export; unverified identities do not resolve."),
        artifact(root, "corporate_action_candidates", rel(root, out_ca), "review_only", ca["candidate_count"], "Normalized corporate-action candidates; no adjustment factors are eligible."),
        artifact(root, "security_master_source", SECURITY_MASTER_CSV, "review_only", sm["record_count"], "Committed security identity/lifecycle master input."),
        artifact(root, "corporate_actions_reviewed_source", CORP_REVIEWED_CSV, "review_only", None, "Reviewed secondary corporate-action candidates."),
        artifact(root, "corporate_actions_zeuton_source", CORP_ZEUTON_CSV, "review_only", None, "Zeuton corporate-action clauses; UNVERIFIED_SOURCE_ONLY."),
        artifact(root, "corporate_actions_suspect_source", CORP_SUSPECT_CSV, "review_only", None, "Corporate-action suspect register."),
        artifact(root, "historical_eligibility_source", SEGMENT_CSV, "review_only", None, "Segment eligibility input."),
        artifact(root, "source_rights_registry", SOURCE_REGISTRY, "review_only", None, "Source registry used for rights adapter."),
    ]
    for kind, manifest_path in [("authenticated_admission_manifest", f"evidence/authenticated_admission_manifest_{stamp}.json"),
                                ("quarantine_resolution_manifest", f"evidence/quarantine_resolution_manifest_{stamp}.json")]:
        p = Path(root) / manifest_path
        if p.is_file():
            artifacts.append(artifact(root, kind, manifest_path, "review_only", None, "Independent authorization manifest; empty without authorized decisions."))
    for q in quarantine["partition_files"]:
        artifacts.append({
            "kind": "quarantine_partition",
            "path": q["path"],
            "status": "quarantined",
            "schema_version": "1.0",
            "sha256": q["sha256"],
            "record_count": q["record_count"],
            "notes": f"Quarantined OHLCV partition {q['year']}.",
        })
    bundle = {
        "schema_version": "scanner_reference_bundle.v1",
        "bundle_version": BUNDLE_VERSION,
        "stamp": stamp,
        "admitted_records": 0,
        "production_activation": False,
        "generated_by": "tools/export_scanner_reference_bundle.py",
        "artifacts": artifacts,
        "adapters": adapters,
    }
    validate_bundle(bundle, root)
    out_bundle.write_text(json.dumps(bundle, indent=2, sort_keys=True) + "\n")
    return {"bundle": str(out_bundle), "security_master": str(out_sm), "corporate_actions": str(out_ca), "adapters": {k: v.get("status") for k, v in adapters.items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default=STAMP_DEFAULT)
    a = ap.parse_args()
    print(json.dumps(export(a.root, a.stamp), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
