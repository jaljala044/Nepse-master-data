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
import json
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


def validate_admission_decision(root, decision):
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
    return errors, normalized


def validate_quarantine_decision(root, decision):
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


def build_manifests(root, stamp, admission_decisions=None, quarantine_decisions=None):
    root = Path(root)
    admissions, rejected_admissions = [], []
    for i, d in enumerate(admission_decisions or []):
        errors, normalized = validate_admission_decision(root, d)
        if normalized:
            admissions.append(normalized)
        else:
            rejected_admissions.append({"index": i, "errors": errors, "decision_id": d.get("decision_id") if isinstance(d, dict) else None})
    resolutions, rejected_resolutions = [], []
    for i, d in enumerate(quarantine_decisions or []):
        errors, normalized = validate_quarantine_decision(root, d)
        if normalized:
            resolutions.append(normalized)
        else:
            rejected_resolutions.append({"index": i, "errors": errors, "decision_id": d.get("decision_id") if isinstance(d, dict) else None})
    admissions.sort(key=lambda x: (x["security_id"], x["decision_id"]))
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
        "notes": "Only authenticated independent decisions can release quarantine exclusions; disposition names are not authorization.",
    }
    return admission_manifest, quarantine_manifest


def export(root, stamp=STAMP_DEFAULT, admission_decisions=None, quarantine_decisions=None):
    root = Path(root)
    admission_manifest, quarantine_manifest = build_manifests(root, stamp, admission_decisions, quarantine_decisions)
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
    a = ap.parse_args()
    admission_decisions, quarantine_decisions = load_decisions(a.decisions)
    print(json.dumps(export(a.root, a.stamp, admission_decisions, quarantine_decisions), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
