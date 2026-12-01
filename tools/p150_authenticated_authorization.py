#!/usr/bin/env python3
"""Produce authenticated admission and quarantine-resolution manifests.

These manifests bind independent authorization decisions to exact evidence.
They never treat Tier-A exception-ledger research approval, disposition names,
or review-only bundle fields as authorization for security-master identity,
corporate-action adjustment, valuation, or quarantine release.

With no decision input the manifests are empty and admitted_records stays 0.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

POLICY_VERSION = "p150.authorization.v1"
ADMISSION_SCHEMA = "authenticated_admission_manifest.v1"
QUARANTINE_SCHEMA = "quarantine_resolution_manifest.v1"
STAMP_DEFAULT = "2026-12-01"

ADMISSION_KIND = "authenticated_admission_decision"
QUARANTINE_KIND = "quarantine_resolution_decision"
ALLOWED_ADMISSION_USES = {
    "security_master_identity", "security_master_valuation", "valuation",
    "corporate_action_adjustment", "ohlcv_consumption",
}
PROHIBITED_ADMISSION_USES = {
    "exception_ledger_tier_a_research", "tier_a_exception_ledger_research",
    "release_gate_tier_a", "research_only",
}
ALLOWED_QUARANTINE_USES = {"ohlcv_quarantine_release", "ohlcv_consumption"}
HEX64 = set("0123456789abcdef")
APPROVAL_ENV_KEY = "NEPSE_APPROVAL_KEY"
AUTHORITY_REGISTRY = "evidence/approval_authorities.json"
APPROVAL_SIGNATURE_PREFIX = "hmac-sha256:"


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _parse_aware(value):
    if not _nonempty(value):
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt


def _approval_payload(kind, bound, authority_id, key_id):
    return {"approval_schema": "p150.approval.v1", "decision_kind": kind,
            "authority_id": authority_id, "key_id": key_id, "decision": bound}


def sign_approval(kind, bound, key, authority_id, key_id):
    return APPROVAL_SIGNATURE_PREFIX + hmac.new(
        key, _canonical(_approval_payload(kind, bound, authority_id, key_id)), hashlib.sha256).hexdigest()


def load_authority_registry(root):
    path = Path(root) / AUTHORITY_REGISTRY
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    entries = doc.get("authorities") if isinstance(doc, dict) else doc
    out = {}
    if not isinstance(entries, list):
        return {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        aid = entry.get("authority_id")
        kid = entry.get("key_id")
        if _nonempty(aid) and _nonempty(kid):
            out[(str(aid).strip(), str(kid).strip())] = entry
    return out


def _authority_entry_errors(entry, permitted_use):
    errors = []
    if entry.get("status") != "active":
        errors.append("approval_authority_not_active")
    pvs = entry.get("policy_versions") or []
    pus = entry.get("permitted_uses") or []
    if POLICY_VERSION not in pvs and "*" not in pvs:
        errors.append("approval_authority_policy_mismatch")
    if permitted_use not in pus and "*" not in pus:
        errors.append("approval_authority_use_mismatch")
    nb = _parse_aware(entry.get("not_before")) if entry.get("not_before") not in (None, "") else None
    ex = _parse_aware(entry.get("expires_at")) if entry.get("expires_at") not in (None, "") else None
    now = datetime.now(timezone.utc)
    if entry.get("not_before") not in (None, "") and nb is None:
        errors.append("approval_authority_not_before_invalid")
    elif nb and nb > now:
        errors.append("approval_authority_not_yet_valid")
    if entry.get("expires_at") not in (None, "") and ex is None:
        errors.append("approval_authority_expires_at_invalid")
    elif ex and ex <= now:
        errors.append("approval_authority_expired")
    if entry.get("revoked_at") not in (None, ""):
        errors.append("approval_authority_revoked")
    return errors


def verify_approval_signature(kind, bound, approval, root, approval_key):
    errors = []
    if not isinstance(approval, dict):
        return ["missing_approval_attestation"]
    aid = approval.get("authority_id")
    kid = approval.get("key_id")
    sig = approval.get("signature")
    if not _nonempty(aid) or not _nonempty(kid):
        errors.append("missing_approval_authority")
    if approval_key is None:
        errors.append("missing_trusted_approval_key")
    registry = load_authority_registry(root)
    entry = registry.get((str(aid or "").strip(), str(kid or "").strip()))
    if entry is None:
        errors.append("untrusted_approval_authority")
    else:
        errors.extend(_authority_entry_errors(entry, bound.get("permitted_use")))
    if not _nonempty(sig) or not sig.startswith(APPROVAL_SIGNATURE_PREFIX):
        errors.append("invalid_approval_signature_format")
    elif approval_key is not None and entry is not None and not errors:
        expected = sign_approval(kind, bound, approval_key, str(aid).strip(), str(kid).strip())
        if not hmac.compare_digest(sig, expected):
            errors.append("approval_signature_mismatch")
    return errors


def _lifecycle_errors(decision):
    errors = []
    now = datetime.now(timezone.utc)
    decided = _parse_aware(decision.get("decided_at"))
    nb = _parse_aware(decision.get("not_before")) if decision.get("not_before") not in (None, "") else None
    ex = _parse_aware(decision.get("expires_at")) if decision.get("expires_at") not in (None, "") else None
    if decision.get("not_before") not in (None, "") and nb is None:
        errors.append("invalid_not_before")
    if decision.get("expires_at") not in (None, "") and ex is None:
        errors.append("invalid_expires_at")
    if nb and decided and nb > decided:
        errors.append("not_before_after_decided_at")
    if ex and decided and ex <= decided:
        errors.append("expires_at_not_after_decided_at")
    if ex and ex <= now:
        errors.append("approval_expired")
    supersedes = decision.get("supersedes")
    if supersedes is not None and (not isinstance(supersedes, list) or any(not _nonempty(x) for x in supersedes)):
        errors.append("invalid_supersedes")
    return errors


def _history_entry(index, kind, decision, status, errors):
    return {
        "index": index,
        "kind": kind,
        "decision_id": decision.get("decision_id") if isinstance(decision, dict) else None,
        "status": status,
        "errors": errors,
    }


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _iso_date(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        from datetime import date
        d = date.fromisoformat(value)
    except ValueError:
        return None
    return value if d.isoformat() == value else None


def _canonical_security_id(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 1 <= value <= 9999999999 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 10:
        n = int(value)
        if str(n) != value or n < 1:
            return None
        return value
    return None


def _aware_not_future(value):
    if not _nonempty(value):
        return False
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return False
    if dt.tzinfo is None or dt.utcoffset() is None:
        return False
    return dt <= datetime.now(timezone.utc)


def _artifact_digest(root, artifact):
    if not isinstance(artifact, dict):
        return "missing_source_artifact"
    path = artifact.get("path")
    sha = artifact.get("sha256")
    if not _nonempty(path) or not _nonempty(sha) or len(sha) != 64 or any(c not in HEX64 for c in sha):
        return "invalid_source_artifact_digest"
    p = (Path(root) / path).resolve()
    try:
        p.relative_to(Path(root).resolve())
    except ValueError:
        return "source_artifact_path_escape"
    if not p.is_file():
        return "source_artifact_missing"
    if sha256_file(p) != sha:
        return "source_artifact_sha256_mismatch"
    return None


def _revocation_state(decision):
    revoked = _nonempty(decision.get("revoked_at")) or _nonempty(decision.get("superseded_by"))
    if revoked:
        return "SUPERSEDED" if _nonempty(decision.get("superseded_by")) else "REVOKED"
    return None


def validate_admission_decision(root, decision, approval_key=None):
    errors = []
    if not isinstance(decision, dict):
        return ["decision_not_object"], None
    if decision.get("kind") != ADMISSION_KIND:
        errors.append("kind_mismatch")
    if not _nonempty(decision.get("decision_id")):
        errors.append("missing_decision_id")
    sid = _canonical_security_id(decision.get("security_id"))
    if sid is None:
        errors.append("invalid_security_id")
    symbol = decision.get("symbol")
    if not _nonempty(symbol):
        errors.append("missing_symbol")
        symbol = ""
    else:
        symbol = symbol.strip().upper()
    interval = decision.get("approved_lifecycle_interval")
    if not isinstance(interval, dict):
        errors.append("missing_approved_lifecycle_interval")
        interval = {}
    vf = _iso_date(interval.get("valid_from"))
    vt_raw = interval.get("valid_to")
    vt = None if vt_raw in (None, "") else _iso_date(vt_raw)
    if vf is None:
        errors.append("invalid_lifecycle_valid_from")
    if vt_raw not in (None, "") and vt is None:
        errors.append("invalid_lifecycle_valid_to")
    if vf and vt and vt < vf:
        errors.append("lifecycle_interval_inverted")
    evidence_ids = decision.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids or any(not _nonempty(x) for x in evidence_ids):
        errors.append("missing_evidence_ids")
    digest_err = _artifact_digest(root, decision.get("source_artifact"))
    if digest_err:
        errors.append(digest_err)
    if not _nonempty(decision.get("reviewer")):
        errors.append("missing_reviewer")
    if not _aware_not_future(decision.get("decided_at")):
        errors.append("invalid_decided_at")
    errors.extend(_lifecycle_errors(decision))
    if decision.get("policy_version") != POLICY_VERSION:
        errors.append("policy_version_mismatch")
    use = decision.get("permitted_use")
    if use in PROHIBITED_ADMISSION_USES or (isinstance(use, str) and "research" in use and use not in ALLOWED_ADMISSION_USES):
        errors.append("research_approval_cannot_authorize_production")
    elif use not in ALLOWED_ADMISSION_USES:
        errors.append("invalid_permitted_use")
    if decision.get("authorization") != "APPROVED":
        errors.append("authorization_not_approved")
    if decision.get("independent_review") is not True:
        errors.append("independent_review_not_true")
    state = _revocation_state(decision)
    if state:
        errors.append(state.lower())
    normalized = None
    if not errors:
        normalized = {
            "decision_id": decision["decision_id"].strip(),
            "security_id": sid,
            "symbol": symbol,
            "approved_lifecycle_interval": {"valid_from": vf, "valid_to": vt},
            "evidence_ids": sorted(set(evidence_ids)),
            "source_artifact": {
                "path": decision["source_artifact"]["path"],
                "sha256": decision["source_artifact"]["sha256"],
            },
            "reviewer": decision["reviewer"].strip(),
            "decided_at": decision["decided_at"],
            "policy_version": POLICY_VERSION,
            "permitted_use": use,
            "authorization": "APPROVED",
            "independent_review": True,
        }
        for opt in ("not_before", "expires_at"):
            if decision.get(opt) not in (None, ""):
                normalized[opt] = decision[opt]
        if decision.get("supersedes"):
            normalized["supersedes"] = sorted(set(decision["supersedes"]))
        approval_errors = verify_approval_signature(ADMISSION_KIND, normalized, decision.get("approval"), root, approval_key)
        if approval_errors:
            errors.extend(approval_errors)
            normalized = None
        else:
            normalized["approval"] = {
                "authority_id": decision["approval"]["authority_id"],
                "key_id": decision["approval"]["key_id"],
                "signature": decision["approval"]["signature"],
            }
    return errors, normalized


def validate_quarantine_decision(root, decision, approval_key=None):
    errors = []
    if not isinstance(decision, dict):
        return ["decision_not_object"], None
    if decision.get("kind") != QUARANTINE_KIND:
        errors.append("kind_mismatch")
    if not _nonempty(decision.get("decision_id")) or not _nonempty(decision.get("independent_decision_id")):
        errors.append("missing_decision_id")
    key = decision.get("quarantine_key")
    if not isinstance(key, dict):
        errors.append("missing_quarantine_key")
        key = {}
    sid = _canonical_security_id(key.get("security_id"))
    if sid is None:
        errors.append("invalid_quarantine_security_id")
    if not _nonempty(key.get("symbol")) or _iso_date(key.get("trade_date")) is None or not _nonempty(key.get("price_basis")):
        errors.append("invalid_quarantine_key")
    original = decision.get("original_exception")
    if not isinstance(original, dict) or not (_nonempty(original.get("exception_id")) or _nonempty(original.get("evidence_ref"))):
        errors.append("missing_original_exception")
    evidence_ids = decision.get("supporting_evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids or any(not _nonempty(x) for x in evidence_ids):
        errors.append("missing_supporting_evidence_ids")
    digest_err = _artifact_digest(root, decision.get("source_artifact"))
    if digest_err:
        errors.append(digest_err)
    if not _nonempty(decision.get("reviewer")):
        errors.append("missing_reviewer")
    if not _aware_not_future(decision.get("decided_at")):
        errors.append("invalid_decided_at")
    errors.extend(_lifecycle_errors(decision))
    if decision.get("policy_version") != POLICY_VERSION:
        errors.append("policy_version_mismatch")
    if decision.get("permitted_use") not in ALLOWED_QUARANTINE_USES:
        errors.append("invalid_permitted_use")
    if decision.get("authorization") != "APPROVED":
        errors.append("authorization_not_approved")
    if decision.get("independent_review") is not True:
        errors.append("independent_review_not_true")
    if decision.get("resolution") != "RELEASE_FROM_QUARANTINE":
        errors.append("resolution_not_release")
    # Disposition/status names are not authorization by themselves.
    if _nonempty(decision.get("disposition")) or _nonempty(decision.get("status")):
        if not all(k in decision for k in ("decision_id", "independent_decision_id", "reviewer", "source_artifact")):
            errors.append("disposition_name_is_not_authorization")
    state = _revocation_state(decision)
    if state:
        errors.append(state.lower())
    normalized = None
    if not errors:
        normalized = {
            "decision_id": decision["decision_id"].strip(),
            "independent_decision_id": decision["independent_decision_id"].strip(),
            "quarantine_key": {
                "security_id": sid,
                "symbol": key["symbol"].strip().upper(),
                "trade_date": key["trade_date"],
                "price_basis": key["price_basis"].strip(),
            },
            "original_exception": original,
            "supporting_evidence_ids": sorted(set(evidence_ids)),
            "source_artifact": {
                "path": decision["source_artifact"]["path"],
                "sha256": decision["source_artifact"]["sha256"],
            },
            "reviewer": decision["reviewer"].strip(),
            "decided_at": decision["decided_at"],
            "policy_version": POLICY_VERSION,
            "permitted_use": decision["permitted_use"],
            "resolution": "RELEASE_FROM_QUARANTINE",
            "authorization": "APPROVED",
            "independent_review": True,
        }
        for opt in ("not_before", "expires_at"):
            if decision.get(opt) not in (None, ""):
                normalized[opt] = decision[opt]
        if decision.get("supersedes"):
            normalized["supersedes"] = sorted(set(decision["supersedes"]))
        approval_errors = verify_approval_signature(QUARANTINE_KIND, normalized, decision.get("approval"), root, approval_key)
        if approval_errors:
            errors.extend(approval_errors)
            normalized = None
        else:
            normalized["approval"] = {
                "authority_id": decision["approval"]["authority_id"],
                "key_id": decision["approval"]["key_id"],
                "signature": decision["approval"]["signature"],
            }
    return errors, normalized


def load_decisions(path):
    if path is None:
        return [], []
    doc = json.loads(Path(path).read_text())
    if isinstance(doc, list):
        return doc, []
    if isinstance(doc, dict):
        return doc.get("admission_decisions", []) or [], doc.get("quarantine_resolution_decisions", []) or []
    return [], []


def _collect_decisions(root, decisions, kind, validator, approval_key):
    entries, rejected_by_index, history = [], {}, []
    decisions = list(decisions or [])
    for i, d in enumerate(decisions):
        errors, normalized = validator(root, d, approval_key)
        if normalized:
            entries.append((i, normalized))
            history.append(_history_entry(i, kind, d, "AUTHORIZED", []))
        else:
            rejected_by_index[i] = errors
            history.append(_history_entry(i, kind, d, "REJECTED", errors))
    seen, deduped = set(), []
    for i, normalized in entries:
        did = normalized["decision_id"]
        if did in seen:
            rejected_by_index[i] = ["duplicate_decision_id"]
            history[i] = _history_entry(i, kind, decisions[i], "REJECTED", ["duplicate_decision_id"])
        else:
            seen.add(did)
            deduped.append((i, normalized))
    superseded = set()
    for _, normalized in deduped:
        superseded.update(normalized.get("supersedes") or [])
    authorized, authorized_indices = [], set()
    for i, normalized in deduped:
        if normalized["decision_id"] in superseded:
            rejected_by_index[i] = ["superseded_by_new_decision"]
            history[i] = _history_entry(i, kind, decisions[i], "REJECTED", ["superseded_by_new_decision"])
        else:
            authorized_indices.add(i)
            authorized.append(normalized)
    rejected = [{"index": i, "errors": rejected_by_index[i],
                 "decision_id": decisions[i].get("decision_id") if isinstance(decisions[i], dict) else None}
                for i in sorted(rejected_by_index)]
    return authorized, rejected, history, sorted(superseded)


def build_manifests(root, stamp, admission_decisions=None, quarantine_decisions=None, approval_key=None):
    root = Path(root)
    admissions, rejected_admissions, admission_history, admission_superseded = _collect_decisions(
        root, admission_decisions, ADMISSION_KIND, validate_admission_decision, approval_key)
    resolutions, rejected_resolutions, quarantine_history, quarantine_superseded = _collect_decisions(
        root, quarantine_decisions, QUARANTINE_KIND, validate_quarantine_decision, approval_key)
    admissions.sort(key=lambda x: (x["security_id"], x["symbol"], x["decision_id"]))
    resolutions.sort(key=lambda x: (x["quarantine_key"]["symbol"], x["quarantine_key"]["trade_date"], x["decision_id"]))
    admission_manifest = {
        "schema_version": ADMISSION_SCHEMA,
        "policy_version": POLICY_VERSION,
        "stamp": stamp,
        "status": "AUTHORIZED_ADMISSIONS_PRESENT" if admissions else "NO_AUTHORIZED_ADMISSIONS",
        "admitted_records": 0,
        "production_activation": False,
        "authorized_admission_count": len(admissions),
        "rejected_admission_count": len(rejected_admissions),
        "admissions": admissions,
        "rejected_admissions": rejected_admissions,
        "decision_history": admission_history,
        "superseded_decision_ids": admission_superseded,
        "notes": "Bindings are authorization decisions only. Canonical admission remains separately gated; Tier-A exception-ledger research approval cannot authorize production use.",
    }
    quarantine_manifest = {
        "schema_version": QUARANTINE_SCHEMA,
        "policy_version": POLICY_VERSION,
        "stamp": stamp,
        "status": "AUTHORIZED_RESOLUTIONS_PRESENT" if resolutions else "NO_AUTHORIZED_RESOLUTIONS",
        "admitted_records": 0,
        "production_activation": False,
        "authorized_resolution_count": len(resolutions),
        "rejected_resolution_count": len(rejected_resolutions),
        "resolutions": resolutions,
        "rejected_resolutions": rejected_resolutions,
        "decision_history": quarantine_history,
        "superseded_decision_ids": quarantine_superseded,
        "notes": "Only authenticated independent decisions can release quarantine exclusions; disposition names are not authorization.",
    }
    return admission_manifest, quarantine_manifest


def _load_approval_key(key_file=None):
    if key_file:
        kf = Path(key_file).resolve()
        try:
            kf.relative_to(Path(__file__).resolve().parent.parent)
            raise ValueError("approval key file must be outside the repository")
        except ValueError as e:
            if "outside the repository" in str(e):
                raise
        if not kf.is_file():
            return None
        material = kf.read_bytes().strip()
    else:
        material = os.environ.get(APPROVAL_ENV_KEY, "").strip().encode()
    if not material:
        return None
    try:
        text = material.decode("ascii")
    except UnicodeDecodeError:
        text = ""
    if len(text) == 64 and all(c in HEX64 for c in text):
        return bytes.fromhex(text)
    return material if len(material) >= 16 else None


def export(root, stamp=STAMP_DEFAULT, admission_decisions=None, quarantine_decisions=None, approval_key=None):
    root = Path(root)
    admission_manifest, quarantine_manifest = build_manifests(root, stamp, admission_decisions, quarantine_decisions, approval_key)
    out_admission = root / "evidence" / f"authenticated_admission_manifest_{stamp}.json"
    out_quarantine = root / "evidence" / f"quarantine_resolution_manifest_{stamp}.json"
    out_admission.write_text(json.dumps(admission_manifest, indent=2, sort_keys=True) + "\n")
    out_quarantine.write_text(json.dumps(quarantine_manifest, indent=2, sort_keys=True) + "\n")
    return {"admission_manifest": str(out_admission), "quarantine_manifest": str(out_quarantine),
            "authorized_admissions": admission_manifest["authorized_admission_count"],
            "authorized_resolutions": quarantine_manifest["authorized_resolution_count"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default=STAMP_DEFAULT)
    ap.add_argument("--decisions", help="optional JSON with admission_decisions and/or quarantine_resolution_decisions")
    ap.add_argument("--approval-key-file", default=None, help="approval HMAC key file outside the repository")
    a = ap.parse_args()
    admission_decisions, quarantine_decisions = load_decisions(a.decisions)
    approval_key = _load_approval_key(a.approval_key_file)
    print(json.dumps(export(a.root, a.stamp, admission_decisions, quarantine_decisions, approval_key), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
