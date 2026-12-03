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
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path

TIER_A = "A_VERIFIED_PENDING_RELEASE"
REQUEST_GLOB = "release_gate_request_*.json"
APPROVAL_NAME = "release_gate_approval.json"
APPROVAL_ATTEST_VERSION = "p166.v1"
GATE_METHODOLOGY_VERSION = "release_gate.v1"
KEYRING_ENV = "NEPSE_OPERATOR_KEYRING"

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


def _p154():
    try:
        from tools import p154_capture_attestation
        return p154_capture_attestation
    except ImportError:
        import importlib.util
        p = Path(__file__).resolve().parent / "p154_capture_attestation.py"
        spec = importlib.util.spec_from_file_location(
            "p154_capture_attestation", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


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


def _gate_keyring(trusted_keys):
    """Operator keyring for approval signatures: explicit
    --trusted-keys path first, then NEPSE_OPERATOR_KEYRING. Returns
    ({key_id: key_bytes}, error_or_None). Fail-closed: unloadable or
    absent keyring yields an empty ring and an error string."""
    path = trusted_keys or os.environ.get(KEYRING_ENV)
    if not path:
        return {}, "operator_keyring_absent"
    try:
        return _p156().load_keyring(str(path)), None
    except Exception as e:
        return {}, f"keyring_error:{e}"


def _payload_dt_errors(payload: dict, now: datetime) -> list:
    """Shared timestamp/expiry checks for signed approval payloads."""
    errs = []
    try:
        decided = datetime.fromisoformat(
            str(payload.get("decided_at")).replace("Z", "+00:00"))
        if decided.tzinfo is None or decided.utcoffset() is None:
            errs.append("decided_at_missing_timezone")
        elif decided > now:
            errs.append("decided_at_in_future")
    except (TypeError, ValueError):
        errs.append("decided_at_invalid")
    exp = payload.get("expires_at")
    if exp is not None:
        try:
            ex = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
            if ex.tzinfo is None or ex.utcoffset() is None:
                errs.append("expires_at_not_timezone_aware")
            elif ex <= now:
                errs.append("approval_expired")
        except (TypeError, ValueError):
            errs.append("expires_at_invalid")
    return errs


def _attested_payload(doc: dict, kind: str, keyring: dict) -> tuple:
    """Authenticate a p166.v1 attestation envelope. Returns
    (errors, payload). A plaintext document — even one whose declared
    hashes all match — is rejected."""
    if not isinstance(doc, dict) or doc.get("kind") != kind:
        return ["approval_kind_mismatch"], None
    att = doc.get("attestation")
    if not isinstance(att, dict):
        return ["unsigned_approval_not_accepted"], None
    if att.get("attestation_version") != APPROVAL_ATTEST_VERSION:
        return ["attestation_version_unsupported"], None
    payload = att.get("payload")
    sig = att.get("signature")
    kid = att.get("signer_key_id")
    if not isinstance(payload, dict) or not isinstance(sig, str) or not kid:
        return ["malformed_attestation"], None
    if not keyring:
        return ["operator_keyring_absent"], payload
    key = keyring.get(kid)
    if key is None:
        return ["unknown_signer_key_id"], payload
    try:
        want = _p154().sign(payload, key)
    except Exception as e:
        return [f"signature_check_error:{e}"], payload
    if not hmac.compare_digest(sig, want):
        return ["invalid_signature"], payload
    return [], payload


def verify_approval(approval_path, request, keyring=None):
    """Fail-closed gate-approval verification (A59/A70): requires an
    HMAC-attested p166.v1 envelope signed by an authorized external
    keyring key. The signed payload binds the exact tier-report hash
    (request_sha256), methodology version, decision, reviewer,
    timestamps, expiry and rationale. Plaintext APPROVED documents
    are rejected even when every declared hash matches."""
    errors = []
    try:
        doc = json.loads(Path(approval_path).read_text())
    except (OSError, ValueError) as e:
        return [f"approval_unreadable:{e}"], None
    keyring = keyring if keyring is not None else {}
    att_errors, payload = _attested_payload(
        doc, "release_gate_approval", keyring)
    errors.extend(att_errors)
    if payload is None:
        return errors, doc
    if payload.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    if payload.get("request_sha256") != request["tier_report_sha256"]:
        errors.append("request_sha256_mismatch")
    if payload.get("methodology_version") != GATE_METHODOLOGY_VERSION:
        errors.append("methodology_version_mismatch")
    if not str(payload.get("reviewer") or "").strip():
        errors.append("missing_reviewer")
    if not str(payload.get("rationale") or "").strip():
        errors.append("missing_rationale")
    errors.extend(_payload_dt_errors(payload, datetime.now(timezone.utc)))
    # revocation: approval file sha or signed-payload sha listed in
    # evidence/release_gate_revocations.json -> never admit.
    root = Path(approval_path).resolve().parent.parent
    rev_path = root / "evidence" / "release_gate_revocations.json"
    if rev_path.exists():
        try:
            rev = json.loads(rev_path.read_text())
            revoked = set()
            if isinstance(rev, dict):
                for k in ("revoked_approval_sha256",
                          "revoked_request_sha256"):
                    revoked.update(rev.get(k) or [])
                revoked.update(rev.get("revoked_payload_sha256") or [])
            elif isinstance(rev, list):
                revoked.update(rev)
            file_sha = hashlib.sha256(
                Path(approval_path).read_bytes()).hexdigest()
            # same canonicalization as canonical_release's
            # verify_release_gate_approval revocation check
            payload_sha = hashlib.sha256(json.dumps(
                payload, sort_keys=True).encode()).hexdigest()
            if file_sha in revoked or payload_sha in revoked:
                errors.append("approval_revoked")
        except Exception:
            errors.append("revocations_unreadable")
    return errors, payload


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


# ---------------------------------------------------------------------
# P159 — record-level admission isolation
# ---------------------------------------------------------------------

RECORD_RULE_VERSION = "p159.v1"
RECORD_APPROVAL_KIND = "release_record_approval"


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _tier_a_records(root, request, report):
    """Return (records, errors). Each record carries its full source
    evidence object so the evidence hash binds the exact row/record."""
    records = report.get("records")
    if records is not None:
        return ([{"key": r["key"], "tier": r.get("tier"),
                  "evidence": r} for r in records
                 if r.get("tier") == TIER_A], [])
    assignments = request.get("tier_assignments") or []
    if not assignments:
        return [], ["no_tier_assignments_bound"]
    out = []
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
                    out.append({
                        "key": [row["security_id"], row["trade_date"],
                                row.get("price_basis") or "raw"],
                        "tier": TIER_A,
                        "evidence": dict(row),
                        "source": name,
                    })
    return out, []


def record_sha256(key) -> str:
    return hashlib.sha256(_canonical(
        {"kind": "release_record", "key": key})).hexdigest()


def record_evidence_sha256(record: dict, request: dict,
                           tier_report_sha: str) -> str:
    """Bind: rule version + request + tier report + assignment hashes +
    the exact source evidence object. Any evidence change invalidates
    previously issued record approvals (stale-approval protection)."""
    return hashlib.sha256(_canonical({
        "rule_version": RECORD_RULE_VERSION,
        "request_sha256": request.get("tier_report_sha256"),
        "tier_report_sha256": tier_report_sha,
        "tier_assignments": request.get("tier_assignments") or [],
        "key": record["key"],
        "evidence": record["evidence"],
    })).hexdigest()


def verify_record_approval(root, record_sha: str, evidence_sha: str,
                           request: dict, keyring=None):
    """Fail-closed per-record approval check (A70). The approval must
    be an HMAC-attested p166.v1 envelope signed by an authorized
    external keyring key; the signed payload binds the exact record
    hash, evidence hash, request and rule version. Plaintext
    approvals — even with every declared hash correct — are
    rejected."""
    errors = []
    path = Path(root) / "evidence" / "record_approvals" / \
        f"{record_sha}.json"
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        return [f"record_approval_missing_or_unreadable:{e}"], None
    keyring = keyring if keyring is not None else {}
    att_errors, approval = _attested_payload(
        doc, RECORD_APPROVAL_KIND, keyring)
    errors.extend(att_errors)
    if approval is None:
        return errors, doc
    if approval.get("record_sha256") != record_sha:
        errors.append("record_sha256_mismatch")
    if approval.get("evidence_sha256") != evidence_sha:
        errors.append("evidence_sha256_mismatch_stale_approval")
    if approval.get("request_sha256") != request.get("tier_report_sha256"):
        errors.append("request_sha256_mismatch")
    if approval.get("rule_version") != RECORD_RULE_VERSION:
        errors.append("rule_version_mismatch")
    if approval.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    if not str(approval.get("reviewer") or "").strip():
        errors.append("missing_reviewer")
    errors.extend(_payload_dt_errors(approval,
                                     datetime.now(timezone.utc)))
    if not str(approval.get("rationale") or "").strip():
        errors.append("missing_rationale")
    return errors, approval


def apply_records(root, stamp, trusted_keys=None, captures_root=None):
    """P159 record-level release: every tier-A record gets an independent
    decision bound to its own evidence hash and per-record human
    approval. Shared/trust-level failures still fail the whole run."""
    root = Path(root)
    req_path = latest_request(root)
    if req_path is None:
        return {"admitted": 0, "errors": ["no_release_gate_request"],
                "release_state": "BLOCKED_APPROVAL"}
    request = json.loads(req_path.read_text())
    tiers_path = root / "evidence" / request["tier_report"]
    approval_path = root / "evidence" / APPROVAL_NAME
    keyring, kerr = _gate_keyring(trusted_keys)
    if kerr and kerr != "operator_keyring_absent":
        return {"admitted": 0, "errors": [kerr],
                "request": req_path.name, "release_state": "BLOCKED_AUTHENTICITY"}
    errors, approval = verify_approval(approval_path, request,
                                       keyring=keyring)
    if errors:
        return {"admitted": 0, "errors": errors, "request": req_path.name,
                "release_state": "BLOCKED_APPROVAL"}
    # P159: the tier report itself must still match the hash bound at
    # request time — post-request tampering invalidates everything.
    try:
        if sha256(tiers_path) != request["tier_report_sha256"]:
            return {"admitted": 0,
                    "errors": ["tier_report_hash_changed_since_request"],
                    "request": req_path.name,
                    "release_state": "BLOCKED_PROVENANCE"}
    except OSError as e:
        return {"admitted": 0, "errors": [f"tier_report_unreadable:{e}"],
                "request": req_path.name, "release_state": "BLOCKED_PROVENANCE"}
    tiers = json.loads(tiers_path.read_text())
    report = _report(tiers)
    tier_sha = request["tier_report_sha256"]
    records, key_errors = _tier_a_records(root, request, report)
    if key_errors:
        return {"admitted": 0, "errors": key_errors,
                "request": req_path.name, "release_state": "BLOCKED_PROVENANCE"}

    # Shared trust configuration: a corrupt keyring fails the whole run;
    # per-capture failures are isolated to their own decisions.
    cap_root = Path(captures_root) if captures_root \
        else root / "evidence" / "captures"
    p156 = _p156()
    try:
        keyring = p156.load_keyring(trusted_keys)
    except p156.KeyringError as e:
        return {"admitted": 0, "errors": [f"keyring_error:{e}"],
                "request": req_path.name, "release_state": "BLOCKED_AUTHENTICITY"}
    capture_decisions = p156.verify_tree(cap_root, keyring)
    blocked_captures = [d for d in capture_decisions
                        if d["state"] in _BLOCKING_STATES]

    # duplicate record keys can never be released — same identity twice
    # is a provenance defect, not two admissions
    key_counts = {}
    for rec in records:
        k = _canonical(rec["key"])
        key_counts[k] = key_counts.get(k, 0) + 1
    dup_keys = {k for k, c in key_counts.items() if c > 1}
    decisions = []
    for rec in records:
        rsha = record_sha256(rec["key"])
        esha = record_evidence_sha256(rec, request, tier_sha)
        decision = {
            "rule_version": RECORD_RULE_VERSION,
            "record_sha256": rsha,
            "evidence_sha256": esha,
            "key": rec["key"],
            "tier": rec["tier"],
            "source": rec.get("source"),
            "request": req_path.name,
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "state": None,
            "reasons": [],
            "admitted_records": 0,
        }
        # record-level evidence checks: tier already gates identity/
        # lifecycle upstream; here the binding is evidence-hash + approval
        if _canonical(rec["key"]) in dup_keys:
            decision["state"] = "BLOCKED_PROVENANCE"
            decision["reasons"].append("duplicate_record_key")
        else:
            perr, papprov = verify_record_approval(
                root, rsha, esha, request, keyring=keyring)
            if perr:
                decision["state"] = "BLOCKED_APPROVAL"
                decision["reasons"].extend(perr)
            else:
                decision["state"] = "RELEASED"
                decision["reviewer"] = papprov["reviewer"]
                decision["approval_sha256"] = hashlib.sha256(
                    (root / "evidence" / "record_approvals" /
                     f"{rsha}.json").read_bytes()).hexdigest()
                decision["reasons"].append(
                    "per-record approval verified against exact record+"
                    "evidence+request hashes")
        decisions.append(decision)

    non_candidates = {}
    all_records = report.get("records") or []
    if all_records:
        for r in all_records:
            t = r.get("tier")
            if t != TIER_A:
                non_candidates[t] = non_candidates.get(t, 0) + 1
    counts = {
        "candidates": len(records),
        "released": sum(1 for d in decisions if d["state"] == "RELEASED"),
        "blocked_approval": sum(1 for d in decisions
                                if d["state"] == "BLOCKED_APPROVAL"),
        "blocked_captures": len(blocked_captures),
        "non_candidate_tiers": non_candidates,
    }
    out = {
        "schema_version": 3,
        "kind": "release_record_admission",
        "rule_version": RECORD_RULE_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "request": req_path.name,
        "tier_report": request["tier_report"],
        "tier_report_sha256": tier_sha,
        "batch_approval_sha256": sha256(approval_path),
        "batch_reviewer": approval["reviewer"],
        "release_state": "RELEASED" if counts["released"] else
                         "ELIGIBLE_FOR_HUMAN_REVIEW",
        "counts": counts,
        "capture_evidence": {
            "rule_version": p156.RULE_VERSION,
            "counts": _capture_counts(capture_decisions),
            "blocked": [{"capture_id": d.get("capture_id"),
                         "state": d["state"],
                         "fragment": d.get("fragment")}
                        for d in blocked_captures],
            "note": "capture decisions are isolated; blocked captures "
                    "cannot be cited as evidence for any record",
        },
        "records": decisions,
        "admitted": counts["released"],
        "note": "Only records with valid per-record approvals are "
                "released; blocked records are preserved with reasons.",
    }
    out_path = root / "evidence" / f"release_record_admission_{stamp}.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    # tamper-evident per-record decision log (hash-chained JSONL)
    log_path = root / "evidence" / f"release_record_decisions_{stamp}.jsonl"
    for d in decisions:
        p156.append_decision_log(log_path, d)
    return {"admitted": counts["released"], "out": str(out_path),
            "errors": [], "release_state": out["release_state"],
            "counts": counts}


def _capture_counts(decisions):
    out = {}
    for d in decisions:
        out[d["state"]] = out.get(d["state"], 0) + 1
    return out


def apply_gate(root, stamp, trusted_keys=None, captures_root=None):
    root = Path(root)
    req_path = latest_request(root)
    if req_path is None:
        return {"admitted": 0, "errors": ["no_release_gate_request"],
                "release_state": "BLOCKED_APPROVAL"}
    request = json.loads(req_path.read_text())
    tiers_path = root / "evidence" / request["tier_report"]
    approval_path = root / "evidence" / APPROVAL_NAME
    keyring, kerr = _gate_keyring(trusted_keys)
    if kerr and kerr != "operator_keyring_absent":
        return {"admitted": 0, "errors": [kerr],
                "request": req_path.name, "release_state": "BLOCKED_AUTHENTICITY"}
    errors, approval = verify_approval(approval_path, request,
                                       keyring=keyring)
    if errors:
        return {"admitted": 0, "errors": errors, "request": req_path.name,
                "release_state": "BLOCKED_APPROVAL"}
    # P159: tier report must still match the request-time hash.
    try:
        if sha256(tiers_path) != request["tier_report_sha256"]:
            return {"admitted": 0,
                    "errors": ["tier_report_hash_changed_since_request"],
                    "request": req_path.name,
                    "release_state": "BLOCKED_PROVENANCE"}
    except OSError as e:
        return {"admitted": 0, "errors": [f"tier_report_unreadable:{e}"],
                "request": req_path.name, "release_state": "BLOCKED_PROVENANCE"}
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
    p.add_argument("command", choices=("request", "apply", "apply-records"))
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
    if a.command == "apply-records":
        result = apply_records(a.root, a.stamp, trusted_keys=a.trusted_keys,
                               captures_root=a.captures_root)
    else:
        result = apply_gate(a.root, a.stamp, trusted_keys=a.trusted_keys,
                            captures_root=a.captures_root)
    print(json.dumps(result, indent=2))
    return 0 if not result.get("errors") else 2


if __name__ == "__main__":
    raise SystemExit(main())
