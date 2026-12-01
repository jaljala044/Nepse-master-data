#!/usr/bin/env python3
"""Generate synthetic P150 approval fixtures for consumer verification.

Writes an ephemeral authority registry, source artifacts, signed decisions,
HMAC key file, and producer manifests under --out. The output directory must be
outside the repository; no real approval authority or production secret is used.
"""
import argparse
import hashlib
import json
import secrets
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p150_authenticated_authorization as auth

STAMP = "2026-12-01"
AUTHORITY_ID = "synthetic-agent2-authority"
KEY_ID = "synthetic-key-1"
REVIEWER = "synthetic-independent-reviewer"


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def artifact(root, rel, obj):
    path = root / rel
    write_json(path, obj)
    return {"path": rel, "sha256": sha256_bytes(path.read_bytes())}


def admission_bound(d):
    interval = d["approved_lifecycle_interval"]
    bound = {
        "decision_id": d["decision_id"].strip(),
        "security_id": d["security_id"],
        "symbol": d["symbol"].strip().upper(),
        "approved_lifecycle_interval": {"valid_from": interval["valid_from"], "valid_to": interval.get("valid_to") or None},
        "evidence_ids": sorted(set(d["evidence_ids"])),
        "source_artifact": d["source_artifact"],
        "reviewer": d["reviewer"].strip(),
        "decided_at": d["decided_at"],
        "policy_version": auth.POLICY_VERSION,
        "permitted_use": d["permitted_use"],
        "authorization": "APPROVED",
        "independent_review": True,
    }
    for opt in ("not_before", "expires_at"):
        if d.get(opt) not in (None, ""):
            bound[opt] = d[opt]
    if d.get("supersedes"):
        bound["supersedes"] = sorted(set(d["supersedes"]))
    return bound


def quarantine_bound(d):
    bound = {
        "decision_id": d["decision_id"].strip(),
        "independent_decision_id": d["independent_decision_id"].strip(),
        "quarantine_key": {
            "security_id": d["quarantine_key"]["security_id"],
            "symbol": d["quarantine_key"]["symbol"].strip().upper(),
            "trade_date": d["quarantine_key"]["trade_date"],
            "price_basis": d["quarantine_key"]["price_basis"].strip(),
        },
        "original_exception": d["original_exception"],
        "supporting_evidence_ids": sorted(set(d["supporting_evidence_ids"])),
        "source_artifact": d["source_artifact"],
        "reviewer": d["reviewer"].strip(),
        "decided_at": d["decided_at"],
        "policy_version": auth.POLICY_VERSION,
        "permitted_use": d["permitted_use"],
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    for opt in ("not_before", "expires_at"):
        if d.get(opt) not in (None, ""):
            bound[opt] = d[opt]
    if d.get("supersedes"):
        bound["supersedes"] = sorted(set(d["supersedes"]))
    return bound


def sign(kind, bound, key):
    return {
        "authority_id": AUTHORITY_ID,
        "key_id": KEY_ID,
        "signature": auth.sign_approval(kind, bound, key, AUTHORITY_ID, KEY_ID),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", help="output directory outside the repository (default: new temp dir)")
    ap.add_argument("--stamp", default=STAMP)
    args = ap.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    out = Path(args.out).resolve() if args.out else Path(tempfile.mkdtemp(prefix="p150_agent2_fixtures_"))
    if out == repo_root or repo_root in out.parents:
        raise SystemExit("--out must be outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise SystemExit("output directory must be empty")

    fixture_root = out / "repo_root"
    evidence = fixture_root / "evidence"
    now = datetime.now(timezone.utc)
    decided_at = now.isoformat()
    key = secrets.token_bytes(32)

    write_json(evidence / "approval_authorities.json", {
        "approval_authority_registry": "p150.approval_authorities.v1",
        "policy_version": auth.POLICY_VERSION,
        "authorities": [{
            "authority_id": AUTHORITY_ID,
            "key_id": KEY_ID,
            "status": "active",
            "policy_versions": [auth.POLICY_VERSION],
            "permitted_uses": ["security_master_identity", "ohlcv_quarantine_release"],
        }],
        "notes": "Synthetic Agent-2 verification fixture only; not a production authority.",
    })

    admission_source = artifact(fixture_root, "evidence/agent2_admission_source.json", {
        "fixture": "p150-agent2-synthetic-admission-source", "admitted_records": 0})
    quarantine_source = artifact(fixture_root, "evidence/agent2_quarantine_source.json", {
        "fixture": "p150-agent2-synthetic-quarantine-source", "admitted_records": 0})

    admission = {
        "kind": auth.ADMISSION_KIND,
        "decision_id": "agent2-synthetic-admission-1",
        "security_id": "100",
        "symbol": "PRIM",
        "approved_lifecycle_interval": {"valid_from": "2020-01-01", "valid_to": "2021-01-01"},
        "evidence_ids": ["evidence/security_identity_lifecycle_master_2026-11-29.csv#100"],
        "source_artifact": admission_source,
        "reviewer": REVIEWER,
        "decided_at": decided_at,
        "not_before": (now - timedelta(days=1)).isoformat(),
        "expires_at": (now + timedelta(days=30)).isoformat(),
        "policy_version": auth.POLICY_VERSION,
        "permitted_use": "security_master_identity",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    admission["approval"] = sign(auth.ADMISSION_KIND, admission_bound(admission), key)

    quarantine = {
        "kind": auth.QUARANTINE_KIND,
        "decision_id": "agent2-synthetic-quarantine-1",
        "independent_decision_id": "agent2-synthetic-independent-1",
        "quarantine_key": {"security_id": "300", "symbol": "UNV", "trade_date": "2026-01-01", "price_basis": "raw"},
        "original_exception": {"exception_id": "agent2-synthetic-exception-1"},
        "supporting_evidence_ids": ["evidence/agent2_quarantine_source.json"],
        "source_artifact": quarantine_source,
        "reviewer": REVIEWER,
        "decided_at": decided_at,
        "not_before": (now - timedelta(days=1)).isoformat(),
        "expires_at": (now + timedelta(days=30)).isoformat(),
        "policy_version": auth.POLICY_VERSION,
        "permitted_use": "ohlcv_quarantine_release",
        "resolution": "RELEASE_FROM_QUARANTINE",
        "authorization": "APPROVED",
        "independent_review": True,
    }
    quarantine["approval"] = sign(auth.QUARANTINE_KIND, quarantine_bound(quarantine), key)

    decisions_path = out / "decisions.json"
    write_json(decisions_path, {
        "admission_decisions": [admission],
        "quarantine_resolution_decisions": [quarantine],
    })
    key_path = out / "approval_key.bin"
    key_path.write_bytes(key)
    key_path.chmod(0o600)

    result = auth.export(fixture_root, args.stamp, [admission], [quarantine], key)
    report = {
        "synthetic": True,
        "production_activation": False,
        "admitted_records": 0,
        "output": str(out),
        "fixture_root": str(fixture_root),
        "decisions": str(decisions_path),
        "approval_key_file": str(key_path),
        "producer_result": result,
        "verify_commands": [
            f"python3 tools/p150_authenticated_authorization.py --root {fixture_root} --stamp {args.stamp} --decisions {decisions_path} --approval-key-file {key_path}",
            f"python3 tools/export_scanner_reference_bundle.py --root {fixture_root} --stamp {args.stamp}",
            f"python3 -m unittest test_p150_authenticated_authorization test_p150_scanner_reference_export -v",
        ],
    }
    write_json(out / "verification_report.json", report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
