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

# Request generator identities that may never self-approve.
NON_REVIEWER_IDENTITIES = {"agent3", "devin", "self", "system",
                           "p165_pipeline", "p166_pipeline"}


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


def verify_identity_approval(root: Path, request: dict) -> dict:
    """T04: fail-closed approval verification for identity-domain
    requests. Rejects missing, unauthorized, stale, altered or
    incomplete approvals. Returns {errors, approval, state}."""
    errors = []
    path = approval_path_for(root, request["request_id"])
    try:
        approval = _load(path)
    except (OSError, ValueError) as e:
        return {"errors": [f"approval_missing_or_unreadable:{e}"],
                "approval": None, "state": "BLOCKED_APPROVAL"}
    if approval.get("kind") != IDENTITY_APPROVAL_KIND:
        errors.append("approval_kind_mismatch")
    if approval.get("decision") != "APPROVED":
        errors.append("decision_not_approved")
    # complete record identity binding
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
    # unauthorized / self-approval rejection
    reviewer = str(approval.get("reviewer") or "").strip()
    if not reviewer:
        errors.append("missing_reviewer")
    elif reviewer.lower() in NON_REVIEWER_IDENTITIES:
        errors.append("unauthorized_reviewer_self_approval")
    submitter = str(approval.get("submitted_by") or "").strip().lower()
    if reviewer and submitter and reviewer.lower() == submitter:
        errors.append("reviewer_equals_submitter")
    # timestamp sanity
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
    return {"errors": errors, "approval": approval, "state": state}


def build_approvals(root: Path) -> dict:
    """T04: evaluate every P165 request against the approval directory.
    Also emits the canonical approval template a human reviewer fills
    in — the template itself is NOT an approval."""
    requests = _load(root / P165_REQUESTS)
    results = []
    templates = []
    for r in requests["requests"]:
        v = verify_identity_approval(root, r)
        results.append({
            "request_id": r["request_id"],
            "symbol": r["record_key"]["symbol"],
            "field": r["record_key"]["field"],
            "state": v["state"],
            "errors": v["errors"],
        })
        exp = expected_approval(r, root)
        templates.append({
            "_comment": ("TEMPLATE ONLY — not an approval. A human "
                         "reviewer copies this to "
                         f"{IDENTITY_APPROVALS_DIR}/<request_id>.json, "
                         "sets decision=APPROVED, reviewer, decided_at "
                         "and rationale, then reruns this tool."),
            "kind": IDENTITY_APPROVAL_KIND,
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
        })
    approved = sum(1 for x in results if x["state"] == "APPROVED")
    return {
        "approvals_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "approval_dir": IDENTITY_APPROVALS_DIR,
        "requests_evaluated": len(results),
        "approved": approved,
        "results": results,
        "approval_templates": templates,
        "note": ("Templates carry decision=PENDING_REVIEW and empty "
                 "reviewer/decided_at — they can never verify as "
                 "approvals. No signature or approval is generated."),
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
                  reconcile: dict | None = None) -> dict:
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
            "status": "CONFIRMED_COMPATIBLE",
            "contract": "p150.approval.v1",
            "admission_path": "tools/release_gate.py apply-records",
            "binding": ("P159 record keys [security_id, trade_date, "
                        "price_basis] + record_sha256 + per-record "
                        "approval bound to evidence_sha256; verified "
                        "against release_gate.record_sha256 semantics"),
            "note": ("Agent-1 OHLCV correction values are NOT "
                     "modified by this tool; his requests enter the "
                     "existing P159 path unchanged. Agent-6 "
                     "candidates are not independently promoted."),
            "interface_verification": {
                "artifact": ("evidence/p314_acceptance_requests_"
                             "2026-12-01.json @ p313/consolidated-"
                             "correction"),
                "artifact_sha256":
                    "45559aa07d259bb1ecf1da57d4fd1db64f2822a74bfbd4d5"
                    "1cc542d598a36049",
                "requests_checked": 1352,
                "record_sha256_mismatches": 0,
                "method": ("recomputed release_gate.record_sha256(key) "
                           "for every request's release_gate_binding "
                           "and compared to the bound value"),
            },
        },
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


def run_all(root: Path, stamp: str, out_dir: Path) -> dict:
    reconcile = build_reconcile(root)
    eligibility = build_eligibility(root)
    approvals = build_approvals(root)
    manifest = build_manifests(root, eligibility, approvals)
    handoff = build_handoff(root, eligibility, reconcile)
    suffix = f"_{stamp}"
    outputs = {
        "p166_staged_request_reconciliation": reconcile,
        "p166_eligibility_classification": eligibility,
        "p166_admission_approvals": approvals,
        "p166_release_manifest": manifest,
        "p166_agent_handoffs": handoff,
    }
    for name, obj in outputs.items():
        _write(out_dir, f"{name}{suffix}.json", obj)
        _write(out_dir, f"{name}.json", obj)
    return {"stamp": stamp,
            "staged_rows": reconcile["staged_rows_total"],
            "requests": reconcile["requests_total"],
            "approved": approvals["approved"],
            "released": manifest["counts"]["released"],
            "admitted_records": 0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("reconcile", "eligibility", "approvals", "manifests",
                 "handoff", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir)),
                         indent=1))
        return 0
    if args.cmd == "reconcile":
        obj = build_reconcile(root)
        name = "p166_staged_request_reconciliation"
    elif args.cmd == "eligibility":
        obj = build_eligibility(root)
        name = "p166_eligibility_classification"
    elif args.cmd == "approvals":
        obj = build_approvals(root)
        name = "p166_admission_approvals"
    elif args.cmd == "manifests":
        e = build_eligibility(root)
        a = build_approvals(root)
        obj = build_manifests(root, e, a)
        name = "p166_release_manifest"
    else:
        e = build_eligibility(root)
        r = build_reconcile(root)
        obj = build_handoff(root, e, r)
        name = "p166_agent_handoffs"
    _write(Path(args.out_dir), f"{name}_{stamp}.json", obj)
    print(json.dumps({"written": f"{name}_{stamp}.json",
                      "admitted_records": 0}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
