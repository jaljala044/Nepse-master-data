"""Independent release gate for exception-ledger admission.

Fail-closed by construction: `evaluate()` in master_admission.py always
reports admitted=0. Records move to admitted ONLY through this gate,
which requires a human-signed approval artifact:

  1. `request`  — emit evidence/release_gate_request_<stamp>.json binding
     the exact tier report (sha256) under review.
  2. Human creates evidence/release_gate_approval.json referencing the
     request sha256, with decision=APPROVED, reviewer identity, and an
     ISO-8601 decided_at timestamp.
  3. `apply`    — verify the approval against the current request and
     emit evidence/release_admission_<stamp>.json listing admitted keys
     (tier A_VERIFIED_PENDING_RELEASE only). Any mismatch, missing field,
     or non-approved decision yields admitted=0 with errors.

This tool never admits on its own; it only mechanically verifies a
recorded human decision. No source data is mutated.
"""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

TIER_A = "A_VERIFIED_PENDING_RELEASE"
REQUEST_GLOB = "release_gate_request_*.json"
APPROVAL_NAME = "release_gate_approval.json"

# P157 release states — no automatic transition into APPROVED/RELEASED.
RELEASE_STATES = {
    "BLOCKED_AUTHENTICITY", "BLOCKED_SOURCE_AUTHORITY", "BLOCKED_PROVENANCE",
    "BLOCKED_IDENTITY", "BLOCKED_LIFECYCLE", "BLOCKED_APPROVAL",
    "ELIGIBLE_FOR_HUMAN_REVIEW", "APPROVED_FOR_RELEASE", "RELEASED",
}

# P156 verifier states that bar release (authenticity/provenance domain).
_BLOCKING_STATES = {
    "INVALID_ATTESTATION": "BLOCKED_AUTHENTICITY",
    "UNKNOWN_SIGNER": "BLOCKED_AUTHENTICITY",
    "KEY_UNAVAILABLE": "BLOCKED_AUTHENTICITY",
    "SOURCE_AUTHORITY_UNVERIFIED": "BLOCKED_SOURCE_AUTHORITY",
    "PROVENANCE_MISMATCH": "BLOCKED_PROVENANCE",
    "CONTENT_HASH_MISMATCH": "BLOCKED_PROVENANCE",
    "QUARANTINED": "BLOCKED_PROVENANCE",
}
# States that are research-safe and never block the gate.
_RESEARCH_STATES = {"DECLARED_UNATTESTED", "VERIFIED_AUTHENTIC",
                    "ELIGIBLE_FOR_REVIEW"}


def _p156():
    """Load the P156 verifier whether imported as a package module or run
    as a standalone script (tools/ on sys.path, not repo root)."""
    try:
        from tools import p156_admission_verification
        return p156_admission_verification
    except ImportError:
        import importlib.util
        p = Path(__file__).resolve().parent / "p156_admission_verification.py"
        spec = importlib.util.spec_from_file_location("p156_admission_verification", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


def verify_capture_evidence(captures_root, trusted_keys_path):
    """P157: independently verify every capture fragment at release time.

    Returns (summary_dict, errors, blocking_state). Fail-closed: any
    attested-but-unverifiable or tampered capture blocks release.
    Legacy DECLARED_UNATTESTED captures are research-only and do not block.
    """
    p156 = _p156()
    try:
        keyring = p156.load_keyring(trusted_keys_path)
    except p156.KeyringError as e:
        return None, [f"keyring_error:{e}"], "BLOCKED_AUTHENTICITY"
    decisions = p156.verify_tree(captures_root, keyring)
    counts = {}
    for d in decisions:
        counts[d["state"]] = counts.get(d["state"], 0) + 1
    bad = [d for d in decisions if d["state"] in _BLOCKING_STATES]
    if bad:
        first = bad[0]["state"]
        return ({"rule_version": p156.RULE_VERSION, "counts": counts,
                 "decisions": decisions},
                [f"capture_{d['state'].lower()}:{d.get('capture_id')}"
                 for d in bad],
                _BLOCKING_STATES[first])
    return {"rule_version": p156.RULE_VERSION, "counts": counts,
            "decisions": decisions}, [], None


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def latest_request(root):
    reqs = sorted((Path(root) / "evidence").glob(REQUEST_GLOB))
    return reqs[-1] if reqs else None


def _report(tiers):
    """Accept both the bare report shape and the wrapped tiers document."""
    return tiers.get("report", tiers) if isinstance(tiers, dict) else {}


def build_request(tiers_path, stamp):
    tiers_path = Path(tiers_path)
    tiers = json.loads(tiers_path.read_text())
    report = _report(tiers)
    # Per-record tier detail lives in the per-set assignment CSVs when the
    # tiers document is aggregate-only; bind them so `apply` can derive
    # admissible keys without trusting unpinned files.
    assignments = []
    for p in sorted(tiers_path.parent.glob("admission_tier_assignments_*.csv")):
        assignments.append({"name": p.name, "sha256": sha256(p)})
    request = {
        "schema_version": 1,
        "kind": "release_gate_request",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "tier_report": tiers_path.name,
        "tier_report_sha256": sha256(tiers_path),
        "tier_assignments": assignments,
        "scope": {
            "records_reviewed": report.get("reviewed"),
            "tier_counts": report.get("tiers"),
            "admitted_before_gate": report.get("admitted"),
        },
        "admissible_tier": TIER_A,
        "instructions": (
            "To approve: create evidence/release_gate_approval.json with "
            "request_sha256 equal to tier_report_sha256, decision=APPROVED, "
            "reviewer, decided_at (ISO-8601 with timezone), and rationale. "
            "Then run: python3 tools/release_gate.py apply --root ."
        ),
    }
    out = Path(tiers_path).parent / f"release_gate_request_{stamp}.json"
    out.write_text(json.dumps(request, indent=2, sort_keys=True) + "\n")
    return request, out


def verify_approval(approval_path, request):
    """Return (errors, approval). Fail-closed: any defect -> errors."""
    errors = []
    try:
        approval = json.loads(Path(approval_path).read_text())
    except (OSError, ValueError) as e:
        return [f"approval_unreadable:{e}"], None
    if approval.get("kind") != "release_gate_approval":
        errors.append("approval_kind_mismatch")
    if approval.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    if approval.get("request_sha256") != request["tier_report_sha256"]:
        errors.append("request_sha256_mismatch")
    if not str(approval.get("reviewer") or "").strip():
        errors.append("missing_reviewer")
    try:
        decided = datetime.fromisoformat(str(approval.get("decided_at")))
        if decided.utcoffset() is None:
            errors.append("decided_at_missing_timezone")
        elif decided > datetime.now(timezone.utc):
            errors.append("decided_at_in_future")
    except (TypeError, ValueError):
        errors.append("decided_at_invalid")
    if not str(approval.get("rationale") or "").strip():
        errors.append("missing_rationale")
    return errors, approval


def _admissible_keys(root, request, report):
    """Return (keys, errors). Fail-closed: any defect -> errors, no keys."""
    records = report.get("records")
    if records is not None:
        return ([r["key"] for r in records if r.get("tier") == TIER_A], [])
    assignments = request.get("tier_assignments") or []
    if not assignments:
        return [], ["no_tier_assignments_bound"]
    keys = []
    for entry in assignments:
        name = entry.get("name")
        if not name:
            return [], ["assignment_entry_missing_name"]
        path = Path(root) / "evidence" / name
        try:
            if sha256(path) != entry.get("sha256"):
                return [], [f"assignment_hash_mismatch:{name}"]
        except OSError:
            return [], [f"assignment_unreadable:{name}"]
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("tier") == TIER_A:
                    keys.append([row["security_id"], row["trade_date"],
                                 row.get("price_basis") or "raw"])
    return keys, []


def apply_gate(root, stamp, trusted_keys=None, captures_root=None):
    root = Path(root)
    req_path = latest_request(root)
    if req_path is None:
        return {"admitted": 0, "errors": ["no_release_gate_request"],
                "release_state": "BLOCKED_APPROVAL"}
    request = json.loads(req_path.read_text())
    tiers_path = root / "evidence" / request["tier_report"]
    approval_path = root / "evidence" / APPROVAL_NAME
    errors, approval = verify_approval(approval_path, request)
    if errors:
        return {"admitted": 0, "errors": errors, "request": req_path.name,
                "release_state": "BLOCKED_APPROVAL"}
    tiers = json.loads(tiers_path.read_text())
    report = _report(tiers)
    keys, key_errors = _admissible_keys(root, request, report)
    if key_errors:
        return {"admitted": 0, "errors": key_errors, "request": req_path.name,
                "release_state": "BLOCKED_PROVENANCE"}
    # P157: independent capture-evidence verification at release time.
    # Attested captures must verify against the operator keyring; legacy
    # unattested captures remain research-only and never block.
    cap_root = Path(captures_root) if captures_root \
        else root / "evidence" / "captures"
    ev_summary, ev_errors, ev_state = verify_capture_evidence(
        cap_root, trusted_keys)
    if ev_errors:
        return {"admitted": 0, "errors": ev_errors,
                "request": req_path.name, "release_state": ev_state,
                "evidence_verification": ev_summary}
    report = {
        "schema_version": 2,
        "kind": "release_admission",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "request": req_path.name,
        "tier_report": request["tier_report"],
        "tier_report_sha256": request["tier_report_sha256"],
        "approval_sha256": sha256(approval_path),
        "reviewer": approval["reviewer"],
        "decided_at": approval["decided_at"],
        "admitted": len(keys),
        "admitted_tier": TIER_A,
        "release_state": "RELEASED",
        "state_transition": "ELIGIBLE_FOR_HUMAN_REVIEW->APPROVED_FOR_RELEASE->RELEASED",
        "evidence_verification": ev_summary,
        "note": "Tier B/C/D records remain non-admitted research/quarantine.",
        "keys": keys,
    }
    out = root / "evidence" / f"release_admission_{stamp}.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    return {"admitted": len(keys), "out": str(out), "errors": [],
            "release_state": "RELEASED"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("request", "apply"))
    p.add_argument("--root", default=".")
    p.add_argument("--stamp", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    p.add_argument("--tiers", help="path to exception_admission_tiers JSON (request only)")
    p.add_argument("--trusted-keys", default=None,
                   help="P156/P157: operator keyring JSON for capture "
                        "attestation verification (apply only)")
    p.add_argument("--captures-root", default=None,
                   help="capture evidence root (default evidence/captures)")
    a = p.parse_args()
    if a.command == "request":
        if not a.tiers:
            p.error("--tiers required for request")
        req, out = build_request(a.tiers, a.stamp)
        print(json.dumps({"request": str(out), "tier_report_sha256": req["tier_report_sha256"]}))
        return 0
    result = apply_gate(a.root, a.stamp, trusted_keys=a.trusted_keys,
                        captures_root=a.captures_root)
    print(json.dumps(result, indent=2))
    return 0 if not result.get("errors") else 2


if __name__ == "__main__":
    raise SystemExit(main())
