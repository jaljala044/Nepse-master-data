#!/usr/bin/env python3
"""Read-only, hash-bound eligibility diagnostics. Never changes admission state."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
from datetime import date
from decimal import Decimal, InvalidOperation
from collections import Counter
from pathlib import Path

if __package__:
    from .value_certification import certify_values
    from .owner_evidence import reconcile_owner
else:
    from value_certification import certify_values
    from owner_evidence import reconcile_owner

KEY_FIELDS = ("symbol", "security_id", "trade_date")
SOURCE_PINS = {
    "owner_evidence": {"repo": "jaljala044/Nepse-master-data", "ref": "121bc020f00be6e88a3bf2e85f1a7f3788219349", "path": "evidence/owner_turnover_20261211_v2/final_9_owner_corrections.csv", "git_blob_sha1": "7a2a76e7ffd7ba733ba8b6a75979e520d820f10d"},
    "ca_evidence": {"repo": "jaljala044/Nepse-master-data", "ref": "e9938f9a7d8de1edc79fcadd891466ac9aedc7a3", "path": "evidence/p275_ca_official_news_reconciliation_2026-12-01.csv", "git_blob_sha1": "3c1b2597c641bbb6da647272e026edd3a53aa7a7"},
    "ledger": {"repo": "jaljala044/Nepse-master-data", "ref": "49b9e8bf41611386372569fa4f5df5d51050f506", "path": "evidence/canonical_record_certification_2026-12-05a.csv", "git_blob_sha1": "9797e7f643d1842ab626eaa0c0507c0a797fb94e"},
    "turnover": {"repo": "jaljala044/Nepse-master-data", "ref": "49b9e8bf41611386372569fa4f5df5d51050f506", "path": "evidence/canonical_record_turnover_2026-12-05a.csv", "git_blob_sha1": "1b598151c07b1a2117024d6fb0f9241086792702"},
    "overlay": {"repo": "jaljala044/Nepse-master-data", "ref": "d1872f44ce27cd59aab06208ed36cc98404882fe", "path": "evidence/a3_p0_turnover/turnover_evidence_overlay_2026-12-05a.csv", "git_blob_sha1": "24b3b2afb30fbee085eb2728f32b2c5b25684894"},
    "blockers": {"repo": "jaljala044/Nepse-master-data", "ref": "60dd691b96fbac2fd9de5c7cb486e621977067b5", "path": "evidence/p0ca_ledger_ca_mapping_2026-12-06.csv", "git_blob_sha1": "bd3ae56b93f3644e4f6010cdf098519498434008"},
}

GATES = ("identity", "lifecycle", "session", "source_bytes", "source_provenance",
         "price_basis", "ca_clearance", "point_in_time", "admission_authority",
         "raw_price_eligible", "raw_price_authenticated", "adjusted_series_eligible")
PASS = {
    "identity": {"VERIFIED"},
    "lifecycle": {"VERIFIED"},
    "session": {"VERIFIED"},
    "source_bytes": {"VERIFIED"},
    "source_provenance": {"VERIFIED"},
    "price_basis": {"RAW_UNADJUSTED", "VERIFIED_ADJUSTED"},
    "ca_clearance": {"VERIFIED", "NOT_APPLICABLE"},
    "point_in_time": {"VERIFIED"},
    "admission_authority": {"VERIFIED"},
    "raw_price_eligible": {"VERIFIED"},
    "raw_price_authenticated": {"VERIFIED"},
    "adjusted_series_eligible": {"VERIFIED", "NOT_APPLICABLE"},
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob_sha1_bytes(data: bytes) -> str:
    header = f"blob {len(data)}".encode("ascii") + bytes([0])
    return hashlib.sha1(header + data).hexdigest()


def parse_csv_bytes(data: bytes, source: str) -> list[dict[str, str]]:
    # Parse the exact immutable byte snapshot whose hashes were checked.
    with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"missing CSV header: {source}")
        return list(reader)


def load_verified_input(name: str, path: Path, expected_sha256: str) -> tuple[list[dict[str, str]], str]:
    data = path.read_bytes()
    actual_sha256 = sha256_bytes(data)
    if actual_sha256.lower() != expected_sha256.lower():
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected_sha256}, got {actual_sha256}")
    expected_blob = SOURCE_PINS[name]["git_blob_sha1"]
    actual_blob = git_blob_sha1_bytes(data)
    if actual_blob != expected_blob:
        raise ValueError(f"Git blob SHA-1 mismatch for {name}: expected {expected_blob}, got {actual_blob}")
    return parse_csv_bytes(data, str(path)), actual_sha256


def read_csv(path: Path) -> list[dict[str, str]]:
    return parse_csv_bytes(path.read_bytes(), str(path))



def key(row: dict[str, str]) -> tuple[str, str, str]:
    values = tuple((row.get(k) or "").strip() for k in KEY_FIELDS)
    if not all(values):
        raise ValueError(f"incomplete record identity: {values!r}")
    return values


def verify_pin(path: Path, expected: str) -> None:
    actual = sha256(path)
    if actual.lower() != expected.lower():
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected}, got {actual}")


def git_blob_sha1(path: Path) -> str:
    return git_blob_sha1_bytes(path.read_bytes())


def verify_source_blob(name: str, path: Path) -> None:
    expected = SOURCE_PINS[name]["git_blob_sha1"]
    actual = git_blob_sha1(path)
    if actual != expected:
        raise ValueError(f"Git blob SHA-1 mismatch for {name}: expected {expected}, got {actual}")



def index_unique(rows: list[dict[str, str]], label: str) -> dict[tuple[str, str, str], dict[str, str]]:
    out = {}
    for row in rows:
        k = key(row)
        if k in out:
            raise ValueError(f"duplicate {label} key: {k!r}")
        out[k] = row
    return out



def normalize_blockers(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Accept either normalized gate rows or the pinned P0-CA ledger mapping."""
    if not rows:
        return rows
    fields = set(rows[0])
    if {"gate", "status", "blocker_code"} <= fields:
        return rows
    required = {"ca_clearance", "point_in_time", "adjusted_series_eligible"}
    if not required <= fields:
        raise ValueError("blocker input must be normalized gate rows or P0-CA mapping columns")
    converted = []
    for row in rows:
        for column, gate in (("ca_clearance", "CORPORATE_ACTION"),
                             ("point_in_time", "PIT"),
                             ("adjusted_series_eligible", "ADJUSTED_SERIES")):
            status = (row.get(column) or "").strip().upper()
            converted.append({
                "symbol": row.get("symbol", ""),
                "security_id": row.get("security_id", ""),
                "trade_date": row.get("trade_date", ""),
                "gate": gate,
                "status": status,
                "blocker_code": status or "MISSING",
            })
    return converted


def diagnose(ledger: list[dict[str, str]], turnover: list[dict[str, str]],
             overlay: list[dict[str, str]], blockers: list[dict[str, str]],
             sidecar_sha256: str | None = None,
             ca_evidence: list[dict[str, str]] | None = None,
             owner_evidence: list[dict[str, str]] | None = None) -> tuple[list[dict], dict]:
    ledger_keys = [key(r) for r in ledger]
    if len(set(ledger_keys)) != len(ledger_keys):
        raise ValueError("duplicate canonical ledger identity; refusing ambiguous row binding")
    sidecar = index_unique(turnover, "turnover sidecar")
    overlay_idx = index_unique(overlay, "turnover overlay")
    blocker_map: dict[tuple[str, str, str], set[str]] = {}
    blocker_gates: dict[tuple[str, str, str], set[str]] = {}
    required_external_gates = {"CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES"}
    for b in blockers:
        k = key(b)
        gate = (b.get("gate") or "").strip().upper()
        code = (b.get("blocker_code") or "").strip()
        if gate not in {"CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES", "PROVENANCE", "IDENTITY", "LIFECYCLE", "SESSION"} or not code:
            raise ValueError(f"invalid blocker row for {k!r}: {b!r}")
        blocker_gates.setdefault(k, set()).add(gate)
        status = (b.get("status") or "").strip().upper()
        if status not in {"PASS", "VERIFIED", "NOT_APPLICABLE"}:
            blocker_map.setdefault(k, set()).add(f"{gate}:{code}")
        elif status == "NOT_APPLICABLE" and gate not in {"CORPORATE_ACTION", "ADJUSTED_SERIES"}:
            blocker_map.setdefault(k, set()).add(f"{gate}:UNSUPPORTED_NOT_APPLICABLE")

    ledger_key_set = set(ledger_keys)
    ledger_by_symbol_date: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    ledger_by_symbol: dict[str, list[tuple[str, str, str]]] = {}
    for ledger_key in ledger_keys:
        ledger_by_symbol_date.setdefault((ledger_key[0], ledger_key[2]), []).append(ledger_key)
        ledger_by_symbol.setdefault(ledger_key[0], []).append(ledger_key)
    ca_by_ledger_key: dict[tuple[str, str, str], dict[str, str]] = {}
    ca_unmatched = 0
    ca_ambiguous = 0
    ca_unmatched_records = []
    ca_ambiguous_records = []
    ca_reconciliation_records = []
    ca_match_status_counts = Counter()
    ca_rows = ca_evidence or []
    ca_seen = set()
    ca_verdict_counts = Counter()
    for ca in ca_rows:
        symbol = (ca.get("symbol") or "").strip()
        event_date = (ca.get("event_date") or "").strip()
        if not symbol or not event_date:
            raise ValueError(f"incomplete CA evidence identity: {ca!r}")
        ca_key = (symbol, event_date)
        if ca_key in ca_seen:
            raise ValueError(f"duplicate CA evidence symbol/date: {ca_key!r}")
        ca_seen.add(ca_key)
        matches = ledger_by_symbol_date.get(ca_key, [])
        verdict = (ca.get("verdict") or "").strip().upper()
        ca_verdict_counts[verdict or "MISSING_VERDICT"] += 1
        base = {
            "symbol": symbol, "event_date": event_date, "verdict": verdict,
            "news_published_date": ca.get("news_published_date", ""),
            "days_offset": ca.get("days_offset", ""),
            "news_headline": ca.get("news_headline", ""),
            "bonus_pct_extracted": ca.get("bonus_pct_extracted", ""),
            "right_ratio_extracted": ca.get("right_ratio_extracted", ""),
            "book_close_dates": ca.get("book_close_dates", ""),
            "news_file": ca.get("news_file", ""),
        }
        if len(matches) == 1:
            ca_by_ledger_key[matches[0]] = ca
            status = "EXACT_SYMBOL_DATE_MATCH"
            reconciliation = {**base, "match_status": status,
                              "matched_security_id": matches[0][1],
                              "candidate_security_ids": matches[0][1],
                              "nearest_prior_trade_date": event_date,
                              "nearest_next_trade_date": event_date,
                              "prior_calendar_days": 0, "next_calendar_days": 0}
        elif not matches:
            ca_unmatched += 1
            symbol_matches = ledger_by_symbol.get(symbol, [])
            security_ids = sorted({match[1] for match in symbol_matches})
            try:
                event_day = date.fromisoformat(event_date)
                prior_dates = sorted({match[2] for match in symbol_matches if match[2] < event_date})
                next_dates = sorted({match[2] for match in symbol_matches if match[2] > event_date})
                prior_date = prior_dates[-1] if prior_dates else ""
                next_date = next_dates[0] if next_dates else ""
                prior_days = (event_day - date.fromisoformat(prior_date)).days if prior_date else None
                next_days = (date.fromisoformat(next_date) - event_day).days if next_date else None
            except ValueError:
                prior_date = next_date = ""
                prior_days = next_days = None
            status = "SYMBOL_FOUND_DATE_NOT_IN_LEDGER" if symbol_matches else "SYMBOL_NOT_IN_LEDGER"
            reconciliation = {**base, "match_status": status,
                              "matched_security_id": "",
                              "candidate_security_ids": "|".join(security_ids),
                              "nearest_prior_trade_date": prior_date,
                              "nearest_next_trade_date": next_date,
                              "prior_calendar_days": prior_days,
                              "next_calendar_days": next_days}
            ca_unmatched_records.append(reconciliation)
        else:
            ca_ambiguous += 1
            status = "MULTIPLE_LEDGER_SECURITY_IDS_FOR_SYMBOL_DATE"
            reconciliation = {**base, "match_status": status,
                              "matched_security_id": "",
                              "candidate_security_ids": "|".join(sorted({match[1] for match in matches})),
                              "nearest_prior_trade_date": event_date,
                              "nearest_next_trade_date": event_date,
                              "prior_calendar_days": 0, "next_calendar_days": 0}
            ca_ambiguous_records.append(reconciliation)
        ca_match_status_counts[status] += 1
        ca_reconciliation_records.append(reconciliation)
    orphan_blocker_keys = set(blocker_gates) - ledger_key_set
    if orphan_blocker_keys:
        raise ValueError(f"blocker register contains {len(orphan_blocker_keys)} keys absent from canonical ledger")

    owner_matches, owner_summary = reconcile_owner(ledger, owner_evidence or [])
    output = []
    cohort_counts = Counter()
    overlap_counts = Counter()
    admission_before_counts = Counter()
    value_certification_counts = {name: Counter() for name in (
        "raw_ohlc_evidence", "raw_volume_evidence", "turnover_value_evidence")}
    for ordinal, row in enumerate(ledger, start=1):
        k = key(row)
        reasons = set()
        ca = ca_by_ledger_key.get(k)
        ca_verdict = (ca.get("verdict") or "").strip().upper() if ca else ""
        if ca_verdict == "OFFICIAL_NEWS_CORROBORATED":
            reasons.add("CA_EVIDENCE:OFFICIAL_NEWS_CORROBORATED_REVIEW_ONLY")
        elif ca_verdict == "OFFICIAL_NEWS_NEARBY_REVIEW":
            reasons.add("CA_EVIDENCE:OFFICIAL_NEWS_NEARBY_REVIEW")
        elif ca_verdict == "NO_OFFICIAL_NEWS_IN_FEED_WINDOW":
            reasons.add("CA_EVIDENCE:PRE_FEED_SOURCE_UNAVAILABLE")
        for gate in GATES:
            value = (row.get(gate) or "").strip().upper()
            if value not in PASS[gate]:
                reasons.add(f"{gate.upper()}:{value or 'MISSING'}")
        reasons.update(blocker_map.get(k, set()))

        t = sidecar.get(k)
        o = overlay_idx.get(k)
        if t and o:
            overlap_counts["sidecar_and_overlay_exact_key"] += 1
        elif t:
            overlap_counts["sidecar_only"] += 1
        elif o:
            overlap_counts["overlay_only"] += 1
        else:
            overlap_counts["no_turnover_overlap"] += 1
        turnover_status = (o.get("turnover_status") or "UNKNOWN").strip().upper() if o else "NO_EXACT_MATCH"
        sources = (o.get("floorsheet_sources") or "").strip() if o else ""
        candidate = (o.get("floorsheet_candidate") or "").strip() if o else ""
        detail = (o.get("floorsheet_detail") or "").strip() if o else ""
        sidecar_value = None
        candidate_value = None
        overlay_value = None
        try:
            sidecar_value = Decimal((t.get("turnover") or "").strip()) if t else None
            if sidecar_value is not None and not sidecar_value.is_finite():
                sidecar_value = None
        except (InvalidOperation, TypeError, ValueError):
            sidecar_value = None
        try:
            candidate_value = Decimal(candidate) if candidate else None
            if candidate_value is not None and not candidate_value.is_finite():
                candidate_value = None
        except (InvalidOperation, TypeError, ValueError):
            candidate_value = None
        try:
            overlay_value = Decimal((o.get("turnover_value") or "").strip()) if o and (o.get("turnover_value") or "").strip() else None
            if overlay_value is not None and not overlay_value.is_finite():
                overlay_value = None
        except (InvalidOperation, TypeError, ValueError):
            overlay_value = None

        detail_values = []
        for item in detail.split(";"):
            if "=" not in item:
                continue
            _, raw_value = item.split("=", 1)
            try:
                parsed = Decimal(raw_value.strip())
                if parsed.is_finite():
                    detail_values.append(parsed)
            except (InvalidOperation, TypeError, ValueError):
                continue
        distinct_detail_values = set(detail_values)
        turnover_recovery_cohort = "UNKNOWN_OR_UNSUPPORTED"
        if o and sidecar_sha256:
            declared = (o.get("sidecar_sha256") or "").strip().lower()
            if declared != sidecar_sha256.lower():
                reasons.add("TURNOVER:SIDECAR_HASH_MISMATCH")
                turnover_status = "SIDECAR_HASH_MISMATCH"

        if turnover_status == "SIDECAR_HASH_MISMATCH":
            reasons.add("TURNOVER:SIDECAR_HASH_MISMATCH")
            turnover_recovery_cohort = "SIDECAR_HASH_MISMATCH"
        elif turnover_status in {"CORROBORATED_OFFICIAL", "CORROBORATED_FLOORSHEET"}:
            if t is None or sidecar_value is None or sidecar_value <= 0:
                reasons.add("TURNOVER:CORROBORATED_STATUS_WITHOUT_VALID_SIDECAR")
                turnover_recovery_cohort = "CORROBORATION_WITHOUT_VALID_SIDECAR"
            elif overlay_value is None or overlay_value != sidecar_value:
                reasons.add("TURNOVER:CORROBORATED_VALUE_MISMATCH")
                turnover_recovery_cohort = "CORROBORATION_VALUE_MISMATCH"
            elif "TURNOVER:SIDECAR_HASH_MISMATCH" in reasons:
                turnover_recovery_cohort = "SIDECAR_HASH_MISMATCH"
            else:
                turnover_recovery_cohort = "CANONICAL_TURNOVER_CORROBORATED"
        elif turnover_status == "MISSING":
            if len(distinct_detail_values) > 1:
                reasons.add("TURNOVER:MULTI_SOURCE_CONFLICT")
                turnover_recovery_cohort = "MULTI_SOURCE_CONFLICT_REVIEW"
            elif candidate_value is not None and candidate_value > 0 and len(sources.split(";")) >= 2:
                reasons.add("TURNOVER:MULTI_SOURCE_CANDIDATE_NOT_IMPORTED")
                turnover_recovery_cohort = "MULTI_SOURCE_EXACT_CANDIDATE_NOT_IMPORTED"
            elif sources:
                reasons.add("TURNOVER:SINGLE_SOURCE_ONLY")
                turnover_recovery_cohort = "SINGLE_SOURCE_ONLY"
            else:
                reasons.add("TURNOVER:NO_SOURCE_COVERAGE")
                turnover_recovery_cohort = "NO_SOURCE_COVERAGE"
        elif turnover_status == "ROUNDING_VARIANCE":
            reasons.add("TURNOVER:ROUNDING_VARIANCE_REVIEW")
            turnover_recovery_cohort = "ROUNDING_VARIANCE_REVIEW"
        elif turnover_status == "FLOORSHEET_CONFLICT":
            reasons.add("TURNOVER:FLOORSHEET_CONFLICT")
            turnover_recovery_cohort = "FLOORSHEET_CONFLICT_REVIEW"
        elif turnover_status == "NO_EXACT_MATCH" and t is not None and sidecar_value is not None and sidecar_value > 0:
            reasons.add("TURNOVER:OVERLAY_ROW_MISSING")
            turnover_recovery_cohort = "SIDECAR_PRESENT_OVERLAY_MISSING"
        else:
            reasons.add(f"TURNOVER:{turnover_status}")
            turnover_recovery_cohort = "UNKNOWN_OR_UNSUPPORTED"


        external = set(blocker_map.get(k, set()))
        missing_gates = required_external_gates - blocker_gates.get(k, set())
        external.update(f"{gate}:REGISTER_ROW_MISSING" for gate in missing_gates)
        reasons.update(external)
        if missing_gates:
            overlap_counts["missing_external_gate_rows"] += len(missing_gates)
        else:
            overlap_counts["complete_external_gate_coverage"] += 1
        # Existing ledger gate attestations are not new provider comparisons.
        raw_attested = all((row.get(g) or "").strip().upper() in PASS[g]
                           for g in ("identity", "lifecycle", "session", "source_bytes",
                                     "source_provenance", "raw_price_eligible",
                                     "raw_price_authenticated")) and row.get("price_basis") == "RAW_UNADJUSTED"
        raw_status = "LEDGER_RAW_PRICE_VERIFIED" if raw_attested else "UNVERIFIED"
        # Do not infer volume certification from a raw price attestation.
        volume_status = "UNVERIFIED"
        turnover_value_status = "UNVERIFIED"
        if turnover_recovery_cohort == "CANONICAL_TURNOVER_CORROBORATED":
            turnover_value_status = "PINNED_OFFICIAL_CORROBORATION" if turnover_status == "CORROBORATED_OFFICIAL" else "PINNED_FLOORSHEET_CORROBORATION"
        elif turnover_recovery_cohort in {"MULTI_SOURCE_CONFLICT_REVIEW", "FLOORSHEET_CONFLICT_REVIEW", "CORROBORATION_VALUE_MISMATCH"}:
            turnover_value_status = "CONFLICT_HOLD"
        elif turnover_recovery_cohort == "ROUNDING_VARIANCE_REVIEW":
            turnover_value_status = "ROUNDING_VARIANCE_HOLD"
        elif turnover_recovery_cohort == "MULTI_SOURCE_EXACT_CANDIDATE_NOT_IMPORTED":
            # Compare exact decimal values using the field certification helper.
            # No verified independent lineage map exists for this overlay.
            labels = [x for x in sources.split(";") if x]
            pairs = [x.split("=", 1) for x in detail.split(";") if x]
            if (all(len(x) == 2 for x in pairs)
                    and len(labels) == len(set(labels))
                    and len(pairs) == len(labels)
                    and {x[0] for x in pairs} == set(labels)):
                target = dict(zip(KEY_FIELDS, k), price_basis="RAW_UNADJUSTED",
                              turnover=candidate)
                try:
                    comparisons = [dict(target, provider_id=label, turnover=value)
                                   for label, value in pairs]
                    turnover_value_status = certify_values(target, comparisons)["fields"]["turnover"]["status"]
                except ValueError:
                    turnover_value_status = "INVALID_EVIDENCE_HOLD"
            else:
                turnover_value_status = "INVALID_EVIDENCE_HOLD"
        for field, status in (("raw_ohlc_evidence", raw_status),
                              ("raw_volume_evidence", volume_status),
                              ("turnover_value_evidence", turnover_value_status)):
            value_certification_counts[field][status] += 1
        owner = owner_matches.get(k, {})
        if owner:
            reasons.add("OWNER_EVIDENCE:" + owner["owner_value_status"])
        # Recovery cohort ranks turnover evidence; independent eligibility gates remain separate.
        cohort = turnover_recovery_cohort
        cohort_counts[cohort] += 1
        admission_before = row.get("eligible", "")
        admission_before_counts[admission_before] += 1
        output.append({
            "ledger_row_ordinal": ordinal,
            "ledger_row_sha256": hashlib.sha256(
                ("\x1f".join(k) + "\x1f" + json.dumps(row, sort_keys=True)).encode()
            ).hexdigest(),
            "symbol": k[0], "security_id": k[1], "trade_date": k[2],
            "ca_evidence_verdict": ca_verdict,
            "ca_event_date": ca.get("event_date", "") if ca else "",
            "ca_news_published_date": ca.get("news_published_date", "") if ca else "",
            "ca_days_offset": ca.get("days_offset", "") if ca else "",
            "ca_news_headline": ca.get("news_headline", "") if ca else "",
            "ca_bonus_pct_extracted": ca.get("bonus_pct_extracted", "") if ca else "",
            "ca_right_ratio_extracted": ca.get("right_ratio_extracted", "") if ca else "",
            "ca_book_close_dates": ca.get("book_close_dates", "") if ca else "",
            "ca_news_file": ca.get("news_file", "") if ca else "",
            "owner_value_status": owner.get("owner_value_status", ""),
            "owner_turnover_candidate_npr": owner.get("owner_turnover_npr", ""),
            "owner_evidence_id": owner.get("evidence_id", ""),
            "raw_ohlc_evidence": raw_status,
            "raw_volume_evidence": volume_status,
            "turnover_value_evidence": turnover_value_status,
            "turnover_overlap": turnover_status,
            "turnover_recovery_cohort": turnover_recovery_cohort,
            "turnover_candidate_value": candidate,
            "turnover_sources": sources,
            "turnover_source_detail": detail,
            "eligibility_result": "BLOCKED" if reasons else "DIAGNOSTIC_CLEAR_REQUIRES_INDEPENDENT_REVIEW",
            "external_blockers": "|".join(sorted(external)),
            "blocker_count": len(reasons),
            "blockers": "|".join(sorted(reasons)),
            "recovery_cohort": cohort,
            "diagnostic_only": "true",
            "admission_status_before": admission_before,
            "admission_status_after": admission_before,
        })
    summary = {
        **owner_summary,
        "value_certification_counts": {k: dict(sorted(v.items())) for k, v in value_certification_counts.items()},
        "value_certification_scope": "PINNED_LEDGER_AND_OVERLAY; OWNER_ASSERTIONS_REVIEW_ONLY; LOCAL_RECOVERY_PENDING",
        "ledger_rows": len(ledger),
        "unique_ledger_keys": len(set(ledger_keys)),
        "turnover_sidecar_keys_outside_ledger": len(set(sidecar) - ledger_key_set),
        "turnover_overlay_keys_outside_ledger": len(set(overlay_idx) - ledger_key_set),
        "cohort_counts": dict(sorted(cohort_counts.items())),
        "recovery_cohort_counts": dict(sorted(cohort_counts.items())),
        "ca_evidence_rows": len(ca_rows),
        "ca_evidence_matched_to_unique_ledger_rows": len(ca_by_ledger_key),
        "ca_evidence_unmatched": ca_unmatched,
        "ca_evidence_ambiguous": ca_ambiguous,
        "ca_evidence_verdict_counts": dict(sorted(ca_verdict_counts.items())),
        "ca_evidence_match_status_counts": dict(sorted(ca_match_status_counts.items())),
        "ca_evidence_reconciliation_records": ca_reconciliation_records,
        "ca_evidence_unmatched_records": ca_unmatched_records,
        "ca_evidence_ambiguous_records": ca_ambiguous_records,
        "diagnostic_clear_candidates": sum(1 for r in output if r["eligibility_result"] == "DIAGNOSTIC_CLEAR_REQUIRES_INDEPENDENT_REVIEW"),
        "blocked_records": sum(1 for r in output if r["eligibility_result"] == "BLOCKED"),
        "admission_status_before_counts": dict(sorted(admission_before_counts.items())),
        "admission_status_after_counts": dict(sorted(admission_before_counts.items())),
        "turnover_overlap_counts": dict(sorted(overlap_counts.items())),
        "admission_status_mutated": False,
        "admitted_records": 0,
        "production": "HOLD",
        "ai_buy": "DISABLED",
    }
    return output, summary



def validate_report_targets(input_paths: dict[str, Path], output: Path, summary: Path) -> Path:
    """Reject report destinations that alias evidence inputs or one another."""
    ca_report = summary.parent / "ca_event_reconciliation.csv"
    targets = {"output": output, "summary": summary, "ca_report": ca_report}
    resolved = {}
    for name, path in targets.items():
        resolved[name] = path.resolve(strict=False)
    if len(set(resolved.values())) != len(resolved):
        raise ValueError("report output paths must be distinct")
    target_items = list(targets.items())
    for index, (left_name, left_path) in enumerate(target_items):
        for right_name, right_path in target_items[index + 1:]:
            if left_path.exists() and right_path.exists():
                try:
                    if os.path.samefile(left_path, right_path):
                        raise ValueError(
                            f"{left_name} and {right_name} report paths alias the same file")
                except OSError:
                    pass
    for target_name, target in targets.items():
        for input_name, source in input_paths.items():
            if target.resolve(strict=False) == source.resolve(strict=False):
                raise ValueError(f"{target_name} report path aliases {input_name} input")
            if target.exists() and source.exists():
                try:
                    if os.path.samefile(target, source):
                        raise ValueError(f"{target_name} report path aliases {input_name} input")
                except OSError:
                    pass
    return ca_report


def _write_csv_temp(target: Path, rows: list[dict], fieldnames: list[str],
                    extrasaction: str = "raise") -> Path:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8", dir=target.parent,
            prefix=f".{target.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction=extrasaction)
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        return temp_path
    except BaseException:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


def _write_text_temp(target: Path, content: str) -> Path:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent,
            prefix=f".{target.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        return temp_path
    except BaseException:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("ledger", "turnover", "overlay", "blockers", "ca_evidence"):
        option_name = name.replace("_", "-")
        p.add_argument(f"--{option_name}", required=True, type=Path)
        p.add_argument(f"--{option_name}-sha256", required=True)
    p.add_argument("--owner-evidence", type=Path)
    p.add_argument("--owner-evidence-sha256")
    p.add_argument("--candidate-manifest", type=Path)
    p.add_argument("--candidate-manifest-sha256")
    p.add_argument("--owner-corrections", type=Path, help="Exact revised #108 CSV")
    p.add_argument("--candidate-output-dir", type=Path)
    p.add_argument("--expected-ledger-rows", type=int, default=211311)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--summary", required=True, type=Path)
    args = p.parse_args()
    paths = {n: getattr(args, n) for n in ("ledger", "turnover", "overlay", "blockers", "ca_evidence")}
    if bool(args.owner_evidence) != bool(args.owner_evidence_sha256):
        p.error("owner evidence and SHA-256 must be supplied together")
    if args.owner_evidence:
        paths["owner_evidence"] = args.owner_evidence
    if bool(args.candidate_manifest) != bool(args.candidate_manifest_sha256):
        p.error("candidate manifest and SHA-256 must be supplied together")
    if bool(args.candidate_output_dir) != bool(args.candidate_manifest or args.owner_corrections):
        p.error("candidate input requires a fresh candidate output directory")
    if args.candidate_output_dir:
        if __package__:
            from . import turnover_candidates as recovered
        else:
            import turnover_candidates as recovered
        sources = recovered.load_manifest(args.candidate_manifest, args.candidate_manifest_sha256) if args.candidate_manifest else []
        evidence_paths = {f"candidate_source_{index}": path for index, (_, path) in enumerate(sources)}
        if args.candidate_manifest:
            evidence_paths["candidate_manifest"] = args.candidate_manifest
        if args.owner_corrections:
            evidence_paths["owner_corrections"] = args.owner_corrections
        report_dir = args.candidate_output_dir.resolve()
        report_paths = [args.output, args.summary, args.summary.parent / "ca_event_reconciliation.csv"]
        if report_dir.exists() or any(path.resolve().is_relative_to(report_dir) for path in report_paths):
            p.error("candidate output directory must be fresh and separate from baseline outputs")
    else:
        evidence_paths = {}
    ca_report = validate_report_targets({**paths, **evidence_paths}, args.output, args.summary)
    verified_rows = {}
    input_sha256 = {}
    for n, path in paths.items():
        verified_rows[n], input_sha256[n] = load_verified_input(
            n, path, getattr(args, f"{n}_sha256"))
    ledger_rows = verified_rows["ledger"]
    if len(ledger_rows) != args.expected_ledger_rows:
        raise ValueError(f"ledger row count mismatch: expected {args.expected_ledger_rows}, got {len(ledger_rows)}")
    rows, summary = diagnose(ledger_rows, verified_rows["turnover"],
                             verified_rows["overlay"], normalize_blockers(verified_rows["blockers"]),
                             ca_evidence=verified_rows["ca_evidence"],
                             owner_evidence=verified_rows.get("owner_evidence"),
                             sidecar_sha256=input_sha256["turnover"])

    if args.candidate_output_dir:
        register, observations, candidate_summary = recovered.reconcile(
            ledger_rows, verified_rows["turnover"], sources, args.owner_corrections)
        idx = {(r["symbol"], r["security_id"], r["trade_date"]): r for r in register}
        for row in rows:
            local = idx.get(key(row))
            row["recovered_turnover_status"] = ("CONFLICT_REVIEW" if local["conflict"] else "CANDIDATE_REVIEW") if local else ""
            row["recovered_turnover_blockers"] = local["blockers"] if local else ""
        candidate_summary["baseline_sha256"] = dict(input_sha256)
        candidate_summary["local_input_status"] = "MANIFEST_PROVIDED" if args.candidate_manifest else "LOCAL_INPUT_BLOCKED"
        candidate_summary["manifest_input_sha256"] = args.candidate_manifest_sha256
        if args.owner_corrections:
            candidate_summary["owner_input"] = {"ref": recovered.OWNER_REF, "path": recovered.OWNER_PATH,
                                                "sha256": recovered.OWNER_SHA256}
            input_sha256["owner_corrections"] = recovered.OWNER_SHA256
        if args.candidate_manifest:
            input_sha256["candidate_manifest"] = args.candidate_manifest_sha256
        recovered.write_reports(args.candidate_output_dir, register, observations, candidate_summary)
        summary["recovered_turnover"] = {**candidate_summary,
                                         "output_manifest_sha256": sha256(args.candidate_output_dir / "manifest.json")}

    # Create both destination directories before any report is opened.
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    csv_fields = list(rows[0]) if rows else [
        "ledger_row_ordinal", "ledger_row_sha256", *KEY_FIELDS, "turnover_overlap",
        "external_blockers", "blocker_count", "blockers", "recovery_cohort",
        "diagnostic_only", "admission_status_before", "admission_status_after"]
    ca_fields = [
        "symbol", "event_date", "verdict", "match_status", "matched_security_id",
        "candidate_security_ids", "nearest_prior_trade_date", "nearest_next_trade_date",
        "prior_calendar_days", "next_calendar_days", "news_published_date",
        "days_offset", "news_headline", "bonus_pct_extracted", "right_ratio_extracted",
        "book_close_dates", "news_file",
    ]
    summary["ca_event_reconciliation_csv"] = ca_report.name
    summary["input_sha256"] = input_sha256
    summary["input_provenance"] = {name: pin for name, pin in SOURCE_PINS.items() if name in paths}

    temporary = []
    try:
        output_tmp = _write_csv_temp(args.output, rows, csv_fields)
        temporary.append((output_tmp, args.output))
        ca_tmp = _write_csv_temp(ca_report, summary["ca_evidence_reconciliation_records"],
                                 ca_fields, extrasaction="ignore")
        temporary.append((ca_tmp, ca_report))
        summary["output_sha256"] = {
            "record_level_csv": sha256(output_tmp),
            "ca_event_reconciliation_csv": sha256(ca_tmp),
        }
        run_material = json.dumps({
            "input_sha256": summary["input_sha256"],
            "output_sha256": summary["output_sha256"],
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")
        summary["diagnostic_run_id"] = hashlib.sha256(run_material).hexdigest()
        summary_tmp = _write_text_temp(args.summary,
                                       json.dumps(summary, indent=2, sort_keys=True) + "\n")
        temporary.append((summary_tmp, args.summary))

        # Publish the manifest last. Its hashes identify the exact CSV pair;
        # a crash during publication cannot make an old manifest validate new files.
        for temp_path, target_path in temporary:
            os.replace(temp_path, target_path)
    finally:
        for temp_path, _ in temporary:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
