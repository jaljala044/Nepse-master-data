#!/usr/bin/env python3
"""L3/T05 — unsigned operator decision package assembler.

Consolidates every human-review package (all batches) plus the
unresolved categories into ONE unsigned decision manifest for the
owner. Nothing here signs anything: every undecided case defaults
to DEFER, no approval artifacts are produced, and the package is
explicitly marked UNSIGNED_PENDING_OWNER_REVIEW.

Output: evidence/owner_decision_package_unsigned_<stamp>.json
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "nepse-owner-decision-package/1"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    root = Path(args.root)
    ev = root / "evidence"

    packages = {}
    batch_files = sorted(ev.glob("review_packages_batch*_latest.json"))
    batch_files += [ev / "review_packages_latest.json"]
    seen_batches = set()
    unresolved = {}
    dup_policy = None
    for bf in batch_files:
        if not bf.exists() or bf in seen_batches:
            continue
        seen_batches.add(bf)
        try:
            d = json.loads(bf.read_text())
        except Exception:
            continue
        for p in d.get("review_packages", []) or []:
            rid = p.get("request_id")
            if rid:
                packages[rid] = p
        cats = d.get("categories") or {}
        for cat, centry in cats.items():
            if cat == "REVIEW_READY":
                continue
            for rid in (centry.get("request_ids") or []):
                unresolved[rid] = {"category": cat,
                                   "batch_file": bf.name,
                                   "batch_sha256": sha256_file(bf)}
        if d.get("duplicate_policy"):
            dup_policy = d["duplicate_policy"]

    decisions = []
    for rid, p in sorted(packages.items()):
        ev_digests = sorted({
            e.get("declared_sha256")
            for e in (p.get("source_evidence") or [])
            if e.get("declared_sha256")})
        decisions.append({
            "request_id": rid,
            "security_id": p.get("security_id"),
            "field": p.get("field"),
            "event_semantics": p.get("event_semantics"),
            "original_value": p.get("original_value"),
            "proposed_value": p.get("proposed_value"),
            "recommended_decision": "DEFER",
            "decision_status": "UNSIGNED_PENDING_OWNER_REVIEW",
            "evidence_sha256": ev_digests,
            "restrictions": p.get("restrictions") or [],
            "reviewer_must_verify":
                p.get("reviewer_must_verify") or [],
        })
    for rid, u in sorted(unresolved.items()):
        decisions.append({
            "request_id": rid,
            "security_id": None,
            "field": None,
            "event_semantics": None,
            "original_value": None,
            "proposed_value": None,
            "recommended_decision": "DEFER",
            "decision_status": "UNRESOLVED_" + u["category"],
            "unresolved_category": u["category"],
            "evidence_sha256": [u["batch_sha256"]],
            "restrictions": ["DO_NOT_APPROVE_WITHOUT_NEW_EVIDENCE"],
            "reviewer_must_verify": [
                "new independent evidence resolving the "
                + u["category"].lower().replace("_", " ")],
        })

    doc = {
        "schema": SCHEMA,
        "kind": "owner_decision_package",
        "generated_at_utc":
            datetime.now(timezone.utc).isoformat(),
        "admitted_records": 0,
        "status": "UNSIGNED_PENDING_OWNER_REVIEW",
        "signed": False,
        "counts": {
            "review_ready_packages": len(packages),
            "unresolved": len(unresolved),
            "total_decisions": len(decisions),
            "default_defer": len(decisions),
        },
        "batches_consumed": sorted(
            {b.name for b in seen_batches if b.exists()}),
        "duplicate_policy_review": dup_policy,
        "decisions": decisions,
        "owner_instructions": {
            "procedure": "docs/OWNER_RELEASE_CHECKLIST.md + "
                         "docs/OPERATOR_SIGNING.md",
            "per_case": [
                "inspect source_evidence resolved bytes",
                "compare original_value vs proposed_value",
                "check corporate-action implications",
                "record APPROVE/REJECT/DEFER + rationale + reviewer",
                "sign via tools/operator_sign.py sign-record "
                "with --expires-at (mandatory)",
                "revocation: evidence/release_gate_revocations.json "
                "or approval revoked flag",
            ],
            "defaults": "every undecided case remains DEFER; "
                        "REVIEW_READY is NOT approval",
            "prohibitions": [
                "no agent may generate owner keys or sign approvals",
                "no approval without external keyring + expiry",
                "unresolved cases require NEW evidence first",
            ],
        },
    }
    out = Path(args.out) if args.out else \
        ev / f"owner_decision_package_unsigned_{args.stamp}.json"
    out.write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps({"ok": True, "out": str(out),
                      "counts": doc["counts"],
                      "package_sha256": sha256_file(out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
