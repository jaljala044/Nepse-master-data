"""Fail-closed, read-only corporate-action FACTUAL REVIEW gate.

No automatic certification, adjustment or production admission is performed.
The caller must supply source files, a pinned manifest, and an independently
verified identity mapping. Missing actions never imply clearance.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import re

SHA = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
RATIO_ACTIONS = {"rights", "merger", "stock_split"}
ACTIONS = RATIO_ACTIONS | {"bonus"}


def _day(value):
    if not isinstance(value, str) or not DAY.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _decimal(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        d = Decimal(str(value))
        return d if d.is_finite() and Decimal("0.000000000001") <= d <= Decimal("1000000") else None
    except (InvalidOperation, ValueError):
        return None


def _source_errors(evidence, manifest, root):
    """Verify actual bytes and signed/pinned manifest expectations, no writes."""
    if not isinstance(evidence, dict) or not evidence.get("path"):
        return ["MISSING_IMMUTABLE_EVIDENCE"]
    path, declared, commit = (evidence.get(k) for k in
                              ("path", "sha256", "source_commit"))
    if not isinstance(path, str) or not isinstance(declared, str) or not SHA.fullmatch(declared):
        return ["MALFORMED_EVIDENCE_REFERENCE"]
    if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        return ["UNPINNED_SOURCE_COMMIT"]
    if not isinstance(manifest, dict) or manifest.get(path) != declared:
        return ["SOURCE_MANIFEST_MISMATCH"]
    if root is None:
        return ["PHYSICAL_SOURCE_NOT_VERIFIED"]
    base = Path(root).resolve()
    rel = Path(path)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        return ["EVIDENCE_PATH_UNSAFE"]
    actual = base / rel
    if actual.is_symlink() or any((base / Path(*rel.parts[:i])).is_symlink()
                                  for i in range(1, len(rel.parts) + 1)):
        return ["EVIDENCE_SYMLINK_REJECTED"]
    if not actual.resolve().is_relative_to(base) or not actual.is_file():
        return ["EVIDENCE_UNAVAILABLE_OR_OUTSIDE_ROOT"]
    try:
        digest = sha256(actual.read_bytes()).hexdigest()
    except OSError:
        return ["EVIDENCE_UNREADABLE"]
    return [] if digest == declared else ["EVIDENCE_BYTES_TAMPERED"]



def _attested_json(ref, manifest, root, *, role):
    """Read immutable, sha-bound JSON attestation rather than trusting a flag."""
    problems = _source_errors(ref, manifest, root)
    if problems:
        return None, [role + "_" + p for p in problems]
    try:
        import json
        data = json.loads((Path(root) / ref["path"]).read_bytes())
    except (OSError, ValueError, TypeError):
        return None, [role + "_UNREADABLE"]
    if not isinstance(data, dict):
        return None, [role + "_INVALID"]
    return data, []


def _attestation_matches(att, event, expected_status):
    source = event.get("evidence")
    if not isinstance(source, dict):
        source = {}
    return (att.get("verification_status") == expected_status
            and att.get("event_id") == event.get("event_id")
            and str(att.get("security_id")) == str(event.get("security_id"))
            and att.get("source_sha256") == source.get("sha256"))


def validate_event(event, manifest, evidence_root, identities, applied_keys=()):
    """Return distinct blocking codes; no absence-of-event inference.

    Expected event:
      event_id, security_id, symbol, action_type, evidence, identity_evidence,
      effective_date, date_evidence, unit_verified, approval_status,
      input_price_basis, factor_basis, factor, and verified action units.
    Date evidence must explicitly attest an ex/effective date, not an AGM,
    announcement, book-closure, application timestamp or an OCR candidate.
    """
    if not isinstance(event, dict):
        return ["MALFORMED_EVENT"]
    bad = []
    def fail(code):
        if code not in bad:
            bad.append(code)

    evidence = event.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {}
    for code in _source_errors(evidence, manifest, evidence_root):
        fail(code)
    sid, sym = event.get("security_id"), event.get("symbol")
    identity_att = None
    identity = identities.get(str(sid)) if isinstance(identities, dict) else None
    if (not isinstance(identity, dict) or identity.get("verified") is not True
            or identity.get("symbol") != sym or not sid or not sym):
        fail("CANONICAL_SECURITY_ID_NOT_VERIFIED")
    else:
        identity_att, identity_errors = _attested_json(
            identity.get("evidence"), manifest, evidence_root, role="IDENTITY")
        for code in identity_errors:
            fail(code)
        if (identity_att is None
                or identity_att.get("verification_status") != "VERIFIED_CANONICAL_IDENTITY"
                or str(identity_att.get("security_id")) != str(sid)
                or identity_att.get("symbol") != sym):
            fail("IDENTITY_ATTESTATION_UNVERIFIED")

    kind = event.get("action_type")
    if kind == "merger":
        predecessor = event.get("predecessor_security_id")
        successor = event.get("successor_security_id")
        successor_identity = (identities.get(str(successor))
                              if isinstance(identities, dict) else None)
        if (str(predecessor) != str(sid) or not successor
                or str(successor) == str(sid)
                or not isinstance(successor_identity, dict)
                or successor_identity.get("verified") is not True
                or not isinstance(identity, dict)):
            fail("MERGER_SUCCESSOR_IDENTITY_UNVERIFIED")
        else:
            successor_doc, problems = _attested_json(
                successor_identity.get("evidence"), manifest,
                evidence_root, role="SUCCESSOR_IDENTITY")
            for p in problems:
                fail(p)
            if (successor_doc is None
                    or successor_doc.get("verification_status") != "VERIFIED_CANONICAL_IDENTITY"
                    or str(successor_doc.get("security_id")) != str(successor)
                    or successor_doc.get("symbol") != successor_identity.get("symbol")
                    or identity_att is None
                    or str(identity_att.get("verified_successor_security_id")) != str(successor)):
                fail("MERGER_SUCCESSOR_IDENTITY_UNVERIFIED")
    if kind not in ACTIONS:
        fail("UNSUPPORTED_ACTION_TYPE")
    if event.get("unit_verified") is not True:
        fail("UNVERIFIED_UNITS")
    if event.get("approval_status") != "VERIFIED_APPROVED":
        fail("UNVERIFIED_APPROVAL")
    approval, problems = _attested_json(
        event.get("approval_attestation"), manifest, evidence_root,
        role="APPROVAL")
    for p in problems:
        fail(p)
    if approval is None or not _attestation_matches(approval, event, "VERIFIED_APPROVED"):
        fail("APPROVAL_ATTESTATION_UNVERIFIED")
    unit, problems = _attested_json(
        event.get("unit_attestation"), manifest, evidence_root, role="UNITS")
    for p in problems:
        fail(p)
    if (unit is None or not _attestation_matches(unit, event, "VERIFIED_ACTION_UNITS")
            or unit.get("action_type") != kind
            or unit.get("declared_percent") != event.get("declared_percent")
            or unit.get("ratio_numerator") != event.get("ratio_numerator")
            or unit.get("ratio_denominator") != event.get("ratio_denominator")
            or unit.get("ratio_direction") != event.get("ratio_direction")):
        fail("UNIT_ATTESTATION_UNVERIFIED")

    effective = _day(event.get("effective_date"))
    if effective is None:
        fail("MISSING_OR_INVALID_EFFECTIVE_DATE")
    provenance = event.get("date_evidence")
    if not isinstance(provenance, dict):
        provenance = {}
    if (not isinstance(provenance, dict)
            or provenance.get("verified") is not True
            or provenance.get("date_type") not in ("ex_date", "effective_date")
            or provenance.get("date") != event.get("effective_date")
            or provenance.get("path") != (evidence or {}).get("path")
            or provenance.get("sha256") != (evidence or {}).get("sha256")):
        fail("EFFECTIVE_DATE_PROVENANCE_UNVERIFIED")
    date_att, problems = _attested_json(
        event.get("date_attestation"), manifest, evidence_root, role="DATE")
    for p in problems:
        fail(p)
    if (date_att is None
            or not _attestation_matches(date_att, event, "VERIFIED_EFFECTIVE_DATE")
            or date_att.get("date") != event.get("effective_date")
            or date_att.get("date_type") not in ("ex_date", "effective_date")
            or date_att.get("date_type") != (provenance or {}).get("date_type")):
        fail("DATE_ATTESTATION_UNVERIFIED")
    if _day(event.get("published_date")) is None:
        fail("MISSING_VERIFIED_PUBLICATION_DATE")
    elif effective is not None and _day(event.get("published_date")) > effective:
        fail("PUBLICATION_AFTER_EFFECTIVE_DATE")

    if event.get("input_price_basis") != "RAW_UNADJUSTED":
        fail("INPUT_PRICE_BASIS_UNSAFE")
    target = event.get("target_price_basis")
    if target not in ("ADJUSTED", "SHARE_COUNT_ONLY"):
        fail("TARGET_PRICE_BASIS_UNDECLARED")
    if event.get("event_id") in (None, ""):
        fail("EVENT_ID_MISSING")
    key = (str(sid), str(event.get("event_id")))
    if key in (applied_keys or ()):
        fail("DOUBLE_ADJUSTMENT")

    factor, basis = _decimal(event.get("factor")), event.get("factor_basis")
    if factor is None:
        fail("INVALID_ADJUSTMENT_FACTOR")
    if basis not in ("share_count_multiplier", "price_multiplier"):
        fail("UNKNOWN_FACTOR_BASIS")
    elif ((basis == "share_count_multiplier" and target != "SHARE_COUNT_ONLY")
            or (basis == "price_multiplier" and target != "ADJUSTED")):
        fail("PRICE_SHARE_BASIS_MISMATCH")
    if kind == "bonus":
        pct = _decimal(event.get("declared_percent"))
        if event.get("declared_percent_unit") != "percent" or pct is None:
            fail("BONUS_PERCENT_UNVERIFIED")
        elif factor is not None and basis in ("share_count_multiplier", "price_multiplier"):
            shares = Decimal(1) + pct / Decimal(100)
            expected = shares if basis == "share_count_multiplier" else Decimal(1) / shares
            if abs(factor - expected) > Decimal("0.000000001"):
                fail("FACTOR_UNIT_OR_DIRECTION_MISMATCH")
    elif kind in RATIO_ACTIONS:
        numerator, denominator = (_decimal(event.get(k)) for k in
                                  ("ratio_numerator", "ratio_denominator"))
        if numerator is None or denominator is None:
            fail("RATIO_UNVERIFIED")
        elif kind == "merger" and event.get("ratio_direction") != "predecessor_to_successor":
            fail("MERGER_RATIO_DIRECTION_UNVERIFIED")
        elif kind == "rights" and event.get("ratio_direction") != "new_per_existing":
            fail("RIGHTS_RATIO_DIRECTION_UNVERIFIED")
        elif kind == "stock_split" and event.get("ratio_direction") != "new_per_old":
            fail("SPLIT_RATIO_DIRECTION_UNVERIFIED")
        elif factor is not None:
            if kind == "rights":
                shares = Decimal(1) + numerator / denominator
            else:
                shares = numerator / denominator
            # Rights and mergers require external pricing terms for a price
            # multiplier. A share count alone cannot prove adjusted prices.
            if basis == "price_multiplier" and kind in ("rights", "merger"):
                fail("PRICING_TERMS_NOT_VERIFIED")
            elif basis == "share_count_multiplier" and abs(factor - shares) > Decimal("0.000000001"):
                fail("FACTOR_UNIT_OR_DIRECTION_MISMATCH")
            elif basis == "price_multiplier" and abs(factor - Decimal(1) / shares) > Decimal("0.000000001"):
                fail("FACTOR_UNIT_OR_DIRECTION_MISMATCH")

    return bad


def record_review(record, events, *, complete_inventory=False,
                  manifest=None, evidence_root=None, identities=None):
    """Conservative mapping only: review consideration NEVER means admission.

    This does not rewrite ledger eligibility, perform adjusted-price conversion,
    or silently treat event absence as proof of no corporate action.
    """
    result = {"status": "BLOCKED", "eligible": False,
              "admitted_records": 0, "affected_event_ids": []}
    if complete_inventory is not True or not isinstance(record, dict):
        result["reason"] = "EVENT_INVENTORY_NOT_PROVEN_COMPLETE"
        return result
    day = _day(record.get("trade_date"))
    if day is None or not record.get("security_id"):
        result["reason"] = "RECORD_IDENTITY_OR_DATE_INVALID"
        return result
    if not isinstance(events, (list, tuple)):
        result["reason"] = "EVENT_COHORT_MALFORMED"
        return result
    candidates = events
    seen = set()
    for event in candidates:
        # An unattributable event may belong to this security. A known-bad
        # same-security event cannot be ignored merely because another event
        # in the cohort has sufficient synthetic review evidence.
        if not isinstance(event, dict) or not event.get("security_id"):
            result["reason"] = "UNATTRIBUTABLE_EVENT_IN_COHORT"
            result["affected_event_ids"] = []
            return result
        duplicate_key = (str(event.get("security_id")), str(event.get("event_id")))
        if duplicate_key in seen:
            result["reason"] = "DUPLICATE_EVENT_IN_COHORT"
            result["affected_event_ids"] = []
            return result
        seen.add(duplicate_key)
        if str(event["security_id"]) != str(record["security_id"]):
            continue
        if validate_event(event, manifest, evidence_root, identities):
            result["reason"] = "UNVERIFIED_RELEVANT_EVENT_IN_COHORT"
            result["affected_event_ids"] = []
            return result
        effective = _day(event.get("effective_date"))
        if effective is not None and day < effective:
            result["affected_event_ids"].append(event["event_id"])
    if not result["affected_event_ids"]:
        result["reason"] = "NO_PROVEN_APPLICABLE_EVENT_NOT_CLEARANCE"
    else:
        result["status"] = "FACTUAL_CLEARANCE_REVIEW_ONLY"
        result["reason"] = "INDEPENDENT_OWNER_AND_PIT_CERTIFICATION_REQUIRED"
    return result
