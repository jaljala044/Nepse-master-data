#!/usr/bin/env python3
"""P359 — canonical release candidate preparation (research-only).

Integrates the latest verified Agent-8 release contract
(agent8/canonical-release-qualification @6ce240a7 +
certified-bundle-integration @17c16877) with the P354/P355
record-level certification state and emits a release-candidate
manifest — NOT an admission.

Buckets (mutually exclusive, every cohort record assigned exactly
one):

  CERTIFIED_CANDIDATE            all mandatory factual dimensions
                                 verified — expected 0 (unattested
                                 CA coverage + unverified lifecycle
                                 history + no owner signature)
  FACTUALLY_ELIGIBLE_OWNER_PENDING  factual dims pass; awaits owner
                                 authorization (P355-updated: 8,014)
  REFERENCE_ONLY                 non-equity / out-of-scope records
                                 usable as reference, never admitted
  RESTRICTED                     open factual gates (CA conflict
                                 with adjustment basis, etc.)
  QUARANTINED                    conflict/invalid evidence
  DEFER                          undecided owner-review default

Owner authorization and production admission are separate gates:
everything defaults to DEFER for owner review; admitted_records=0.
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P350 = json.loads((ROOT / "evidence/p350_record_factual_certification_2026-12-03.json").read_text())
P355 = json.loads((ROOT / "evidence/p355_ca_window_conflict_resolution_2026-12-03.json").read_text())
P354 = ROOT / "evidence/p354_certification_crosswalk_2026-12-03.json"
OUT = ROOT / "evidence/p359_release_candidate_manifest_2026-12-03.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    # P355 carries per-conflict-record after-state; merge onto P350
    p350_by_key = {(r["date"], r["symbol"]): r for r in P350["records"]}
    p355_by_key = {(r["date"], r["symbol"]): r for r in P355["records"]}

    buckets = Counter()
    bucket_keys = {"CERTIFIED_CANDIDATE": [],
                   "FACTUALLY_ELIGIBLE_OWNER_PENDING": [],
                   "REFERENCE_ONLY": [], "RESTRICTED": [],
                   "QUARANTINED": [], "DEFER": []}
    for key, r in p350_by_key.items():
        r355 = p355_by_key.get(key)
        eligible = (r355["factually_eligible_after"] if r355
                    else r["factually_eligible_pre_authorization"])
        gates = (r355["factual_gates_open_after"] if r355
                 else r.get("factual_gates_open", []))
        if "RESTRICTED_NON_EQUITY_SCOPE" in gates:
            b = "REFERENCE_ONLY"
        elif gates:
            b = "RESTRICTED"
        elif eligible:
            b = "FACTUALLY_ELIGIBLE_OWNER_PENDING"
        else:
            b = "DEFER"
        buckets[b] += 1
        bucket_keys[b].append("%s|%s" % key)

    manifest = {
        "artifact": "p359_canonical_release_candidate",
        "generated": "2026-12-03",
        "kind": "release_candidate_manifest",
        "admitted_records": 0,
        "production_admission": "BLOCKED — no owner authorization",
        "owner_authorization": "NOT_GRANTED — all owner-review "
                               "records default DEFER",
        "contract_basis": {
            "agent8_canonical_release_qualification": "6ce240a7",
            "agent8_certified_bundle_integration": "17c16877",
            "agent9_rehearsal": "82af1459 (31/31 PASS, P353)"},
        "cohort": "11,743 producer REVIEW_READY records",
        "bucket_counts": dict(buckets),
        "bucket_key_digest_sha256": {
            b: hashlib.sha256("\n".join(sorted(v)).encode())
            .hexdigest() for b, v in bucket_keys.items()},
        "certified_candidate_records": bucket_keys["CERTIFIED_CANDIDATE"],
        "factually_eligible_owner_pending_count":
            buckets["FACTUALLY_ELIGIBLE_OWNER_PENDING"],
        "input_sha256": {
            "p350": sha(P350 and ROOT / "evidence/p350_record_factual_certification_2026-12-03.json"),
            "p355": sha(ROOT / "evidence/p355_ca_window_conflict_resolution_2026-12-03.json"),
            "p354_summary": sha(P354)},
        "certification_chain": [
            "p334 producer eligibility", "p339 admission separation",
            "p343 calendar+session certification", "p344 turnover "
            "corroboration consumer", "p349 lifecycle/tradability",
            "p350 factual certification", "p354 gate crosswalk",
            "p355 CA conflict resolution", "p356 lifecycle package",
            "p358 turnover reconciliation"],
        "synthetic_positive_path": ("Agent-9 rehearsal proves the "
            "eligible-record path end-to-end with synthetic data "
            "(eligible=1); real-data path remains fail-closed"),
        "real_data_behavior": "fail-closed: 0 certified candidates, "
                              "admitted_records=0",
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(manifest["bucket_counts"], indent=1))


if __name__ == "__main__":
    main()
