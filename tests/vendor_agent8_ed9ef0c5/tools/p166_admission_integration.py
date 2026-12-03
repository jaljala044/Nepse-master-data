#!/usr/bin/env python3
"""P166 — authenticated admission integration & release readiness.

Integrates the P165 identity-recovery outputs into the EXISTING
authenticated admission infrastructure (P156/P157/P159 release gate,
record-level approvals). This tool adds only the missing identity-
domain binding: reconciliation of staged rows to review requests,
eligibility classification, identity-record approval verification,
versioned release manifests and machine-readable agent handoffs.

It does NOT admit anything. `admitted_records=0` throughout; canonical
admission still requires a human-signed approval artifact verified by
this code — and none exists.

Subcommands (or `all`):
  reconcile   staged rows <-> review requests mapping (T02)
  eligibility per-record eligibility classes (T03/T06/T07)
  approvals   identity-record approval schema + verifier (T04)
  manifests   versioned release manifests (T08)
  handoff     Agent-2 / Agent-6 / Agent-1 machine-readable handoffs
              (T05/T09)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p166.v1"
METHODOLOGY_VERSION = "p166.v1"

P165_REQUESTS = "evidence/p165_admission_requests.json"
P165_STAGED = "evidence/p165_staged_identity_corrections.json"
P165_FACTS = "evidence/p165_recovered_identity_facts.json"
P165_ISIN = "evidence/p165_isin_validation.json"
P165_READINESS = "evidence/p165_release_readiness.json"
P164_REVIEW = "evidence/p164_listing_isin_review.json"
MASTER_CSV = "evidence/security_identity_lifecycle_master_2026-11-29.csv"

IDENTITY_APPROVAL_KIND = "identity_record_approval"
IDENTITY_APPROVALS_DIR = "evidence/identity_record_approvals"
IDENTITY_REVOCATIONS = "evidence/identity_approval_revocations.json"
APPROVAL_ATTEST_VERSION = "p166.v1"

# Request generator identities that may never self-approve.
NON_REVIEWER_IDENTITIES = {"agent3", "devin", "self", "system",
                           "p165_pipeline", "p166_pipeline"}


def _p154():
    p = Path(__file__).resolve().parent / "p154_capture_attestation.py"
    spec = importlib.util.spec_from_file_location("p154_attestation", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _p156():
    p = Path(__file__).resolve().parent / "p156_admission_verification.py"
    spec = importlib.util.spec_from_file_location(
        "p156_admission_verification", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_keyring(path):
    """Operator keyring via the P156 loader — refuses keyrings inside
    the repo; returns {} when no path supplied (fail-closed upstream)."""
    if not path:
        return {}
    return _p156().load_keyring(str(path))


def _sha256_obj(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=True).encode()).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path: Path):
    return json.loads(Path(path).read_text())


def _p165():
    """Load the P165 module (same standalone-script pattern as P156)."""
    p = Path(__file__).resolve().parent / "p165_identity_recovery.py"
    spec = importlib.util.spec_from_file_location("p165_recovery", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _master_rows(root: Path) -> dict:
    with open(root / MASTER_CSV, newline="") as fh:
        return {r["symbol"]: r for r in csv.DictReader(fh)}


def _canonical_master_row_sha(row: dict) -> str:
    return _sha256_obj({"kind": "security_master_row",
                        "row": {k: (row.get(k) or "")
                                for k in sorted(row)}})


# ------------------------------------------------------------- reconcile -

def _request_index(requests_doc: dict) -> dict:
    """Index requests by (symbol, field)."""
    idx = {}
    for r in requests_doc["requests"]:
        rk = r["record_key"]
        idx[(rk["symbol"], rk["field"])] = r
    return idx


def build_reconcile(root: Path) -> dict:
    """T02: map every staged row and every request to an explicit
    disposition. Nothing is silently dropped."""
    staged = _load(root / P165_STAGED)
    requests = _load(root / P165_REQUESTS)
    ridx = _request_index(requests)
    master = _master_rows(root)

    staged_dispositions = []
    for s in staged["staged_rows"]:
        sym, change = s["symbol"], s["change"]
        field = ("isin" if change == "isin_evidence_binding"
                 else change.replace("_candidate", ""))
        # ALICL event staged rows use event-kind names already
        req = ridx.get((sym, field))
        if req is None and change == "listing_trading_date_candidate":
            field = "listing_trading_date_candidate"
            req = ridx.get((sym, field))
        if req is not None:
            staged_dispositions.append({
                "symbol": sym, "staged_change": change,
                "request_id": req["request_id"],
                "disposition": "REQUESTED",
                "reason": "staged candidate bound to review request",
            })
        else:
            staged_dispositions.append({
                "symbol": sym, "staged_change": change,
                "request_id": None,
                "disposition": "EXCLUDED_NO_REQUEST",
                "reason": ("no P165 review request exists — candidate "
                           "rests on classification-capture metadata "
                           "only, lacks document-level direct evidence"),
            })

    matched_request_ids = {sd["request_id"] for sd in staged_dispositions
                           if sd["request_id"]}
    request_only = []
    for r in requests["requests"]:
        rk = r["record_key"]
        if r["request_id"] not in matched_request_ids:
            request_only.append({
                "request_id": r["request_id"],
                "symbol": rk["symbol"], "field": rk["field"],
                "disposition": "REQUEST_WITHOUT_STAGED_ROW",
                "reason": ("review request has no corresponding staged "
                           "master row — corporate-action evidence "
                           "domain (HBL successor shares) transferred "
                           "to Agent-4; not a lifecycle change"),
            })

    counts = {}
    for sd in staged_dispositions:
        counts[sd["disposition"]] = counts.get(sd["disposition"], 0) + 1
    return {
        "reconcile_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "inputs": {"staged": P165_STAGED, "requests": P165_REQUESTS,
                   "master": MASTER_CSV},
        "staged_rows_total": len(staged["staged_rows"]),
        "requests_total": len(requests["requests"]),
        "staged_dispositions": staged_dispositions,
        "request_only": request_only,
        "disposition_counts": counts,
        "admitted_records": 0,
    }


# ----------------------------------------------------------- eligibility -

# Dependency blocks: facts whose resolution is owned elsewhere or
# requires evidence that does not yet exist.
DEPENDENCY_BLOCKS = {
    ("ALICL", "share_trading_commencement"):
        "listing_vs_commencement_semantics_conflict",
    ("HBL", "successor_share_listing"):
        "agent4_corporate_action_evidence_domain",
    ("BPCL", "listing_trading_date_candidate"):
        "dedicated_listing_circular_unavailable",
    ("CBBL", "listing_trading_date_candidate"):
        "dedicated_listing_circular_unavailable",
    ("MNBBL", "listing_trading_date_candidate"):
        "dedicated_listing_circular_unavailable",
    ("SADBL", "listing_trading_date_candidate"):
        "dedicated_listing_circular_unavailable",
}

ELIGIBILITY_CLASSES = [
    "INTEGRITY_VALID", "REVIEW_READY", "EVIDENCE_INCOMPLETE",
    "DEPENDENCY_BLOCKED", "INDEPENDENTLY_APPROVED",
    "CANONICALLY_ADMITTED",
]


def _has_page_evidence(request: dict) -> bool:
    for ev in request.get("evidence", []):
        if ev.get("page") is not None and ev.get("excerpt"):
            return True
    return False


def _has_source_hash_evidence(request: dict) -> bool:
    for ev in request.get("evidence", []):
        if ev.get("sha256") or ev.get("document_sha256"):
            return True
    return False


def classify_request(request: dict, p165mod) -> dict:
    """T03/T06/T07: assign exactly one eligibility class. Integrity
    validity is necessary but never sufficient for review-ready."""
    errors = p165mod.verify_request_integrity(request)
    rk = request["record_key"]
    key = (rk["symbol"], rk["field"])
    base = {
        "request_id": request["request_id"],
        "symbol": rk["symbol"], "field": rk["field"],
        "security_id": rk.get("security_id"),
        "integrity_errors": errors,
        "integrity_valid": not errors,
        "restrictions": [],
    }
    if errors:
        base["eligibility_class"] = "EVIDENCE_INCOMPLETE"
        base["class_reason"] = "integrity_verification_failed"
        return base
    # T07 dependency blocks take precedence over readiness
    if key in DEPENDENCY_BLOCKS:
        base["eligibility_class"] = "DEPENDENCY_BLOCKED"
        base["class_reason"] = DEPENDENCY_BLOCKS[key]
        base["restrictions"].append(DEPENDENCY_BLOCKS[key])
        return base
    if rk["field"] == "isin":
        # T06: ISIN values validated but carry NO effective/assignment
        # date — reference use only, never retrospective identity.
        base["eligibility_class"] = "EVIDENCE_INCOMPLETE"
        base["class_reason"] = ("isin_value_valid_but_no_effective_"
                                "date_in_source")
        base["restrictions"] += [
            "no_retrospective_identity_assignment",
            "no_historical_isin_continuity_claim",
            "reference_use_only_pending_effective_date_evidence"]
        return base
    if _has_page_evidence(request):
        base["eligibility_class"] = "REVIEW_READY"
        base["class_reason"] = ("direct document evidence with page "
                                "reference and verbatim excerpt")
        return base
    if _has_source_hash_evidence(request):
        base["eligibility_class"] = "EVIDENCE_INCOMPLETE"
        base["class_reason"] = ("source-hash provenance present but "
                                "no page-level document evidence")
        return base
    base["eligibility_class"] = "EVIDENCE_INCOMPLETE"
    base["class_reason"] = "no_supporting_evidence_bound"
    return base


def build_eligibility(root: Path) -> dict:
    requests = _load(root / P165_REQUESTS)
    p165mod = _p165()
    classified = [classify_request(r, p165mod)
                  for r in requests["requests"]]
    counts = {c: sum(1 for x in classified
                     if x["eligibility_class"] == c)
              for c in ELIGIBILITY_CLASSES}
    # independently approved / canonically admitted are always zero
    # until a verified identity_record_approval artifact exists;
    # build_approvals supplies the verifier used to promote them.
    return {
        "eligibility_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "classes": ELIGIBILITY_CLASSES,
        "class_counts": counts,
        "note": ("INTEGRITY_VALID is tracked per-record via "
                 "integrity_valid flag; a request may be integrity-"
                 "valid yet EVIDENCE_INCOMPLETE — valid hashes never "
                 "imply sufficient factual evidence. APPROVED/ADMITTED "
                 "counts are populated only by verified approval "
                 "artifacts (see p166_admission_approvals)."),
        "records": classified,
        "admitted_records": 0,
    }


# -------------------------------------------------------------- approvals -

def approval_path_for(root: Path, request_id: str) -> Path:
    return (Path(root) / IDENTITY_APPROVALS_DIR / f"{request_id}.json")


def proposed_value_sha256(request: dict) -> str:
    return _sha256_obj(request.get("proposed_value"))


def original_value_sha256(root: Path, request: dict) -> str:
    """SHA-256 of the canonical master row the request would modify.
    Returns None when no master row exists for the symbol."""
    sym = request["record_key"]["symbol"]
    master = _master_rows(root)
    row = master.get(sym)
    return _canonical_master_row_sha(row) if row else None


def expected_approval(request: dict, root: Path) -> dict:
    """The exact binding an identity_record_approval must carry."""
    rk = request["record_key"]
    return {
        "request_id": request["request_id"],
        "request_sha256": request.get("evidence_sha256"),
        "record_key": rk,
        "proposed_value_sha256": proposed_value_sha256(request),
        "original_value_sha256": original_value_sha256(root, request),
        "methodology_version": request.get("methodology_version"),
        "submitted_by": "agent3-p165",
    }


def _approval_content_sha(approval: dict) -> str:
    return _sha256_obj(approval)


def _check_revocations(root: Path, request: dict,
                       approval: dict) -> list[str]:
    """T02: revoked approvals are rejected. Revocation list is an
    operator artifact at evidence/identity_approval_revocations.json."""
    path = Path(root) / IDENTITY_REVOCATIONS
    if not path.exists():
        return []
    try:
        doc = _load(path)
    except (OSError, ValueError):
        return ["revocation_list_unreadable"]
    revs = doc.get("revocations") or []
    hits = []
    asha = _approval_content_sha(approval)
    for r in revs:
        if r.get("request_id") == request["request_id"] or \
                r.get("approval_sha256") == asha:
            hits.append(r.get("reason") or "revoked")
    return [f"approval_revoked:{h}" for h in hits]


def _verify_source_hashes(root: Path, source_hashes) -> list[str]:
    """T02: entries of shape {label: {path, sha256}} are verified
    against actual repo files; bare-string sha256 entries are recorded
    as declared-only (external artifacts not present in repo)."""
    errors = []
    if not isinstance(source_hashes, dict):
        return ["source_hashes_not_object"]
    for label, entry in source_hashes.items():
        if isinstance(entry, str):
            continue  # declared-only external hash
        if not isinstance(entry, dict):
            errors.append(f"source_hash_malformed:{label}")
            continue
        rel, want = entry.get("path"), entry.get("sha256")
        if not rel or not want:
            errors.append(f"source_hash_incomplete:{label}")
            continue
        fp = Path(root) / rel
        try:
            fp.resolve().relative_to(Path(root).resolve())
        except ValueError:
            errors.append(f"source_hash_path_escape:{label}")
            continue
        if not fp.is_file():
            errors.append(f"source_artifact_missing:{label}")
            continue
        if _sha256_file(fp) != want:
            errors.append(f"source_artifact_hash_mismatch:{label}")
    return errors


def _attestation_errors(root: Path, request: dict, doc: dict,
                        keyring: dict) -> tuple[list[str], dict | None]:
    """T01/T02: authenticate the approval envelope. Returns
    (errors, payload). The signed payload IS the approval content —
    every binding field is inside the HMAC-covered bytes."""
    errors = []
    att = doc.get("attestation")
    if not isinstance(att, dict):
        return ["unsigned_approval_not_accepted"], None
    if att.get("attestation_version") != APPROVAL_ATTEST_VERSION:
        errors.append("attestation_version_mismatch")
    payload = att.get("payload")
    sig = att.get("signature")
    kid = att.get("signer_key_id")
    if not isinstance(payload, dict) or not isinstance(sig, str) \
            or not kid:
        errors.append("malformed_attestation")
        return errors, None
    # fail closed when the operator keyring is unavailable
    if not keyring:
        errors.append("key_unavailable")
        return errors, payload
    key = keyring.get(kid)
    if key is None:
        errors.append("unknown_signer")
        return errors, payload
    import hmac as _hmac
    expected = _p154().sign(payload, key)
    if not _hmac.compare_digest(sig, expected):
        errors.append("invalid_signature_forged_or_altered")
        return errors, payload
    return errors, payload


def verify_identity_approval(root: Path, request: dict,
                             keyring: dict | None = None) -> dict:
    """T01/T02/T04: fail-closed approval verification.

    Requires an HMAC-attested approval (P154 signature scheme over the
    canonical payload) signed by a key in the operator keyring. The
    signed payload binds the complete record identity, original and
    proposed values, effective dates, restrictions, source hashes and
    methodology version. Rejects missing, unsigned, forged, stale,
    altered, revoked, incomplete or self approvals."""
    root = Path(root)
    keyring = keyring if keyring is not None else {}
    errors = []
    path = approval_path_for(root, request["request_id"])
    try:
        doc = _load(path)
    except (OSError, ValueError) as e:
        return {"errors": [f"approval_missing_or_unreadable:{e}"],
                "approval": None, "state": "BLOCKED_APPROVAL"}
    if doc.get("kind") != IDENTITY_APPROVAL_KIND:
        errors.append("approval_kind_mismatch")
    att_errors, approval = _attestation_errors(root, request, doc,
                                               keyring)
    errors.extend(att_errors)
    if att_errors:
        # authentication failure dominates — report the specific
        # fail-closed state, mirroring P156 decision states
        if "key_unavailable" in att_errors:
            state = "KEY_UNAVAILABLE"
        elif "unknown_signer" in att_errors:
            state = "UNKNOWN_SIGNER"
        elif any("invalid_signature" in e or "malformed" in e
                 or "unsigned" in e or "version" in e
                 for e in att_errors):
            state = "INVALID_ATTESTATION"
        else:
            state = "BLOCKED_APPROVAL"
        return {"errors": errors, "approval": doc, "state": state}
    if approval is None:
        return {"errors": errors, "approval": doc,
                "state": "INVALID_ATTESTATION"}
    # ---- semantic checks on the signed payload ----
    if approval.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    for field in ("request_id", "record_key", "proposed_value_sha256",
                  "original_value_sha256", "methodology_version",
                  "effective_dates", "restrictions", "source_hashes"):
        if field not in approval:
            errors.append(f"missing_binding_field:{field}")
    expect = expected_approval(request, root)
    if approval.get("request_id") != expect["request_id"]:
        errors.append("request_id_mismatch")
    if approval.get("request_sha256") != expect["request_sha256"]:
        errors.append("request_sha256_mismatch_stale_approval")
    if approval.get("record_key") != expect["record_key"]:
        errors.append("record_key_mismatch_altered_identity")
    if approval.get("proposed_value_sha256") != \
            expect["proposed_value_sha256"]:
        errors.append("proposed_value_sha256_mismatch")
    if approval.get("original_value_sha256") != \
            expect["original_value_sha256"]:
        errors.append("original_value_sha256_mismatch")
    if approval.get("methodology_version") != \
            expect["methodology_version"]:
        errors.append("methodology_version_mismatch")
    # ---- authenticated reviewer authority ----
    reviewer = str(approval.get("reviewer") or "").strip()
    signer = str(doc.get("attestation", {}).get("signer_key_id") or "")
    if not reviewer:
        errors.append("missing_reviewer")
    elif reviewer.lower() in NON_REVIEWER_IDENTITIES:
        errors.append("unauthorized_reviewer_self_approval")
    submitter = str(approval.get("submitted_by") or "").strip().lower()
    if reviewer and submitter and reviewer.lower() == submitter:
        errors.append("reviewer_equals_submitter")
    if not signer:
        errors.append("missing_signer_key_id")
    # ---- revocation ----
    errors.extend(_check_revocations(root, request, approval))
    # ---- actual source artifact hashes ----
    errors.extend(_verify_source_hashes(
        root, approval.get("source_hashes")))
    # ---- timestamp sanity ----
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
    state = "APPROVED" if not errors else "BLOCKED_APPROVAL"
    return {"errors": errors, "approval": approval, "state": state,
            "signer_key_id": signer or None,
            "approval_sha256": _approval_content_sha(approval)}


def build_approvals(root: Path, keyring: dict | None = None) -> dict:
    """T01-T04: evaluate every P165 request against the approval
    directory. Also emits the attested approval envelope a human
    reviewer signs — the template itself is NOT an approval and can
    never verify (empty signature, PENDING_REVIEW decision)."""
    root = Path(root)
    keyring = keyring if keyring is not None else {}
    requests = _load(root / P165_REQUESTS)
    results = []
    templates = []
    for r in requests["requests"]:
        v = verify_identity_approval(root, r, keyring)
        results.append({
            "request_id": r["request_id"],
            "symbol": r["record_key"]["symbol"],
            "field": r["record_key"]["field"],
            "state": v["state"],
            "signer_key_id": v.get("signer_key_id"),
            "approval_sha256": v.get("approval_sha256"),
            "errors": v["errors"],
        })
        exp = expected_approval(r, root)
        payload = {
            "decision": "PENDING_REVIEW",
            **{k: exp[k] for k in
               ("request_id", "request_sha256", "record_key",
                "proposed_value_sha256", "original_value_sha256",
                "methodology_version", "submitted_by")},
            "effective_dates": {},
            "restrictions": [],
            "source_hashes": {},
            "reviewer": "",
            "decided_at": "",
            "rationale": "",
        }
        templates.append({
            "_comment": ("TEMPLATE ONLY — not an approval. A human "
                         "reviewer fills the payload, signs it with "
                         "the P154 HMAC scheme (p154_capture_"
                         "attestation.sign) using an operator keyring "
                         "key, and writes the envelope to "
                         f"{IDENTITY_APPROVALS_DIR}/<request_id>.json. "
                         "Then rerun with --trusted-keys."),
            "kind": IDENTITY_APPROVAL_KIND,
            "attestation": {
                "attestation_version": APPROVAL_ATTEST_VERSION,
                "signer_key_id": "",
                "payload": payload,
                "signature": "",
            },
        })
    approved = sum(1 for x in results if x["state"] == "APPROVED")
    return {
        "approvals_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "approval_dir": IDENTITY_APPROVALS_DIR,
        "attestation_version": APPROVAL_ATTEST_VERSION,
        "trusted_keyring_supplied": bool(keyring),
        "requests_evaluated": len(results),
        "approved": approved,
        "results": results,
        "approval_templates": templates,
        "note": ("Templates carry decision=PENDING_REVIEW and an empty "
                 "signature — they can never verify as approvals. "
                 "Approvals require an HMAC attestation signed by a "
                 "key in the operator keyring (outside the repo). "
                 "No signature or approval is generated here."),
        "admitted_records": 0,
    }


# -------------------------------------------------------------- manifests -

def _artifact_sha(root: Path, rel: str):
    p = root / rel
    return {"path": rel,
            "sha256": _sha256_file(p) if p.exists() else None}


def build_manifests(root: Path, eligibility: dict,
                    approvals: dict) -> dict:
    """T08: versioned admission manifest binding exact source
    artifacts, per-record eligibility, approval evidence refs and
    release restrictions. Versioned; supersedes prior manifests."""
    source_artifacts = [
        _artifact_sha(root, P165_REQUESTS),
        _artifact_sha(root, P165_STAGED),
        _artifact_sha(root, P165_FACTS),
        _artifact_sha(root, P165_ISIN),
        _artifact_sha(root, P164_REVIEW),
        _artifact_sha(root, MASTER_CSV),
    ]
    records = []
    for rec in eligibility["records"]:
        rid = rec["request_id"]
        appr = next((a for a in approvals["results"]
                     if a["request_id"] == rid), {})
        records.append({
            "request_id": rid,
            "symbol": rec["symbol"],
            "field": rec["field"],
            "security_id": rec.get("security_id"),
            "eligibility_class": rec["eligibility_class"],
            "integrity_valid": rec["integrity_valid"],
            "restrictions": rec["restrictions"],
            "approval_state": appr.get("state", "BLOCKED_APPROVAL"),
            "release_state": ("RELEASED" if appr.get("state") ==
                              "APPROVED" else "NOT_RELEASED"),
            "admitted": False,
        })
    return {
        "manifest_version": "p166.manifest.v1",
        "supersedes": None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "domain": "security_identity_lifecycle",
        "source_artifacts": source_artifacts,
        "approval_contract": "p166.identity_record_approval.v1",
        "upstream_gate": ("tools/release_gate.py apply-records "
                          "(P159) for OHLCV tier-A records; identity "
                          "domain uses identity_record_approval files "
                          "verified by this tool"),
        "records": records,
        "counts": {
            "records": len(records),
            "released": sum(1 for r in records if r["release_state"]
                            == "RELEASED"),
            "pending": sum(1 for r in records
                           if r["release_state"] == "NOT_RELEASED"),
        },
        "restrictions_global": [
            "no canonical admission without verified human approval",
            "no retrospective ISIN identity assignment",
            "listing date != trading commencement date",
            "unresolved identities restrict only affected securities",
        ],
        "admitted_records": 0,
    }


# ---------------------------------------------------------------- handoff -

def build_handoff(root: Path, eligibility: dict,
                  reconcile: dict | None = None,
                  agent1_result: dict | None = None) -> dict:
    """T05/T09: machine-readable states for Agent-2 (application
    consumption), Agent-6 (sector identity refs) and Agent-1 (gate
    interface confirmation)."""
    agent2_records = []
    # staged candidates excluded from requests still restrict their
    # securities — surface them explicitly (T09 scoping rule)
    if reconcile:
        for sd in reconcile["staged_dispositions"]:
            if sd["disposition"] == "EXCLUDED_NO_REQUEST":
                agent2_records.append({
                    "request_id": None,
                    "symbol": sd["symbol"],
                    "field": sd["staged_change"],
                    "security_id": None,
                    "admission_state": "DEPENDENCY_BLOCKED",
                    "approval_state": "NO_REQUEST_EXISTS",
                    "feature_eligibility": {
                        "listing_dates": "blocked_no_direct_evidence",
                        "lifecycle": "blocked_until_evidence",
                    },
                    "restrictions": [sd["reason"]],
                })
    agent6_refs = []
    for rec in eligibility["records"]:
        agent2_records.append({
            "request_id": rec["request_id"],
            "symbol": rec["symbol"],
            "field": rec["field"],
            "security_id": rec.get("security_id"),
            "admission_state": rec["eligibility_class"],
            "approval_state": "PENDING_INDEPENDENT_REVIEW",
            "feature_eligibility": {
                "isin": ("restricted_reference_only"
                         if rec["field"] == "isin" else "not_applicable"),
                "listing_dates": ("blocked_until_approval"
                                  if "listing" in rec["field"] or
                                  "trading" in rec["field"]
                                  else "not_applicable"),
                "lifecycle": "blocked_until_approval",
            },
            "restrictions": rec["restrictions"],
        })
        if rec["field"] == "isin" and rec["integrity_valid"]:
            agent6_refs.append({
                "symbol": rec["symbol"],
                "security_id": rec.get("security_id"),
                "isin": (rec.get("proposed_isin") or
                         _isin_for(root, rec["symbol"])),
                "usable_for": "current_security_reference_only",
                "restrictions": [
                    "no_historical_isin_continuity_claim",
                    "no_retrospective_identity_assignment",
                    "effective_date_unknown",
                ],
                "approval_state": "PENDING_INDEPENDENT_REVIEW",
            })
    return {
        "handoff_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "agent2_admission_states": {
            "records": agent2_records,
            "policy": ("Unresolved identity records restrict ONLY the "
                       "affected securities/fields; unrelated "
                       "application features and validated datasets "
                       "are unaffected."),
        },
        "agent6_identity_references": {
            "references": agent6_refs,
            "policy": ("ISIN references are current-identity only; "
                       "no historical continuity or retrospective "
                       "assignment may be derived."),
        },
        "agent1_gate_interface": {
            "status": ("VERIFIED" if agent1_result and
                       agent1_result.get("verified") else
                       "NOT_RUN_ARTIFACT_UNAVAILABLE"),
            "contract": "p150.approval.v1",
            "admission_path": "tools/release_gate.py apply-records",
            "binding": ("P159 record keys [security_id, trade_date, "
                        "price_basis] + record_sha256 + per-record "
                        "approval bound to evidence_sha256; verified "
                        "against release_gate.record_sha256 semantics"),
            "verification": agent1_result,
            "note": ("Agent-1 OHLCV correction values are NOT "
                     "modified by this tool; his requests enter the "
                     "existing P159 path unchanged. Agent-6 "
                     "candidates are not independently promoted."),
        },
        "admitted_records": 0,
    }


# ------------------------------------------------- Agent-1 verification --

def verify_agent1_bindings(requests_path: Path) -> dict:
    """T03: deterministic verification of Agent-1's release_gate_binding
    record_sha256 values against tools/release_gate.py. Computed at run
    time — never hardcoded."""
    import importlib.util as _iu
    spec = _iu.spec_from_file_location(
        "release_gate", Path(__file__).resolve().parent
        / "release_gate.py")
    rg = _iu.module_from_spec(spec)
    spec.loader.exec_module(rg)
    path = Path(requests_path)
    doc = _load(path)
    requests = doc.get("requests") or []
    mismatches, missing, checked = [], 0, 0
    for r in requests:
        gb = r.get("release_gate_binding") or {}
        key = gb.get("key")
        if not key:
            missing += 1
            continue
        checked += 1
        if rg.record_sha256(key) != gb.get("record_sha256"):
            mismatches.append(r.get("gap_id") or r.get("request_id"))
    return {
        "artifact": str(path),
        "artifact_sha256": _sha256_file(path),
        "artifact_kind": doc.get("artifact"),
        "approval_contract": doc.get("approval_contract"),
        "methodology_version": doc.get("methodology_version"),
        "requests_total": len(requests),
        "bindings_checked": checked,
        "bindings_missing": missing,
        "record_sha256_mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "verified": checked > 0 and not mismatches and not missing,
        "method": ("recomputed release_gate.record_sha256(key) for "
                   "every release_gate_binding and compared to the "
                   "bound value"),
    }


# ------------------------------------------------------------- Agent-8 --

def build_agent8_interface(root: Path, manifest: dict) -> dict:
    """T04: authenticated admission interface for Agent-8's release
    engine. Projects identity-domain approval state into the
    release_admission view his engine consumes — admitted keys appear
    ONLY for APPROVED (HMAC-verified) records; with no approvals this
    is an empty, fail-closed view."""
    admitted_keys = []
    for rec in manifest["records"]:
        if rec["release_state"] == "RELEASED":
            admitted_keys.append({
                "domain": "security_identity_lifecycle",
                "request_id": rec["request_id"],
                "record_key": {"symbol": rec["symbol"],
                               "field": rec["field"],
                               "security_id": rec.get("security_id")},
            })
    return {
        "interface_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "consumer": "agent8/canonical-release",
        "upstream_contract": ("identity_record_approval (HMAC-attested, "
                              "operator keyring) -> p166 manifest -> "
                              "this view"),
        "release_admission_view": {
            "kind": "release_admission",
            "domain": "security_identity_lifecycle",
            "manifest_version": manifest["manifest_version"],
            "admitted": len(admitted_keys),
            "keys": admitted_keys,
            "note": ("Empty unless every record carries a verified "
                     "identity_record_approval. Agent-8's engine "
                     "consumes release_admission artifacts; this view "
                     "is the identity-domain projection — it admits "
                     "nothing by itself."),
        },
        "restrictions": manifest.get("restrictions_global", []),
        "admitted_records": 0,
    }


def _isin_for(root: Path, symbol: str):
    isin_doc = _load(root / P165_ISIN)
    for r in isin_doc["rows"]:
        if r["symbol"] == symbol:
            return r["isin_master"]
    return None


# -------------------------------------------------------------------- CLI -

def _write(out: Path, name: str, obj) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True)
                            + "\n")


def run_all(root: Path, stamp: str, out_dir: Path,
            trusted_keys: str | None = None,
            agent1_requests: str | None = None) -> dict:
    root = Path(root)
    keyring = _load_keyring(trusted_keys)
    reconcile = build_reconcile(root)
    eligibility = build_eligibility(root)
    approvals = build_approvals(root, keyring)
    manifest = build_manifests(root, eligibility, approvals)
    agent8 = build_agent8_interface(root, manifest)
    agent1 = (verify_agent1_bindings(Path(agent1_requests))
              if agent1_requests else None)
    handoff = build_handoff(root, eligibility, reconcile, agent1)
    suffix = f"_{stamp}"
    outputs = {
        "p166_staged_request_reconciliation": reconcile,
        "p166_eligibility_classification": eligibility,
        "p166_admission_approvals": approvals,
        "p166_release_manifest": manifest,
        "p166_agent8_release_interface": agent8,
        "p166_agent_handoffs": handoff,
    }
    for name, obj in outputs.items():
        _write(out_dir, f"{name}{suffix}.json", obj)
        _write(out_dir, f"{name}.json", obj)
    if agent1:
        _write(out_dir, "p166_agent1_interface_verification.json",
               agent1)
    return {"stamp": stamp,
            "staged_rows": reconcile["staged_rows_total"],
            "requests": reconcile["requests_total"],
            "approved": approvals["approved"],
            "released": manifest["counts"]["released"],
            "agent1_verified": bool(agent1 and agent1["verified"]),
            "admitted_records": 0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("reconcile", "eligibility", "approvals", "manifests",
                 "handoff", "agent8", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
        sp.add_argument("--trusted-keys", default=None,
                        help="operator keyring JSON (outside repo) "
                             "for attested-approval verification")
        sp.add_argument("--agent1-requests", default=None,
                        help="path to Agent-1 p314 acceptance "
                             "requests JSON for deterministic "
                             "binding verification")
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir),
                                 getattr(args, "trusted_keys", None),
                                 getattr(args, "agent1_requests", None)),
                         indent=1))
        return 0
    if args.cmd == "reconcile":
        obj = build_reconcile(root)
        name = "p166_staged_request_reconciliation"
    elif args.cmd == "eligibility":
        obj = build_eligibility(root)
        name = "p166_eligibility_classification"
    elif args.cmd == "approvals":
        keyring = _load_keyring(getattr(args, "trusted_keys", None))
        obj = build_approvals(root, keyring)
        name = "p166_admission_approvals"
    elif args.cmd == "manifests":
        keyring = _load_keyring(getattr(args, "trusted_keys", None))
        e = build_eligibility(root)
        a = build_approvals(root, keyring)
        obj = build_manifests(root, e, a)
        name = "p166_release_manifest"
    elif args.cmd == "agent8":
        keyring = _load_keyring(getattr(args, "trusted_keys", None))
        e = build_eligibility(root)
        a = build_approvals(root, keyring)
        m = build_manifests(root, e, a)
        obj = build_agent8_interface(root, m)
        name = "p166_agent8_release_interface"
    else:
        e = build_eligibility(root)
        r = build_reconcile(root)
        a1 = (verify_agent1_bindings(Path(args.agent1_requests))
              if getattr(args, "agent1_requests", None) else None)
        obj = build_handoff(root, e, r, a1)
        name = "p166_agent_handoffs"
    _write(Path(args.out_dir), f"{name}_{stamp}.json", obj)
    print(json.dumps({"written": f"{name}_{stamp}.json",
                      "admitted_records": 0}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
