#!/usr/bin/env python3
"""A06/A07 — successor regression verification + H-matrix acceptance
package for Agent-11.

Maps every A01-A07 remediation item (and the predecessor findings
they close) to exact resolving commits, test commands, expected vs
actual results, artifact digests, blockers and owners. Also carries
the H01-H100 requirement-level matrix: explicitly enumerated rows
for the documented hardening cases (H85-H100) plus the suite-level
coverage row for H01-H84 pending Agent-11's canonical ID register.

Submission artifact only — no self-approval.
Research-only: admitted_records=0.
"""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evidence/a06_a07_regression_acceptance_2026-12-03.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def head():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


A_ITEMS = [
    {"id": "A01", "finding": "original staging captures not packaged "
     "for independent review",
     "severity": "HIGH", "root_cause": "evidence lived only in "
     "gitignored staging root; no indexed digest manifest",
     "corrective": "tools/a01_original_evidence_package.py — 632 "
     "original files re-hashed, 632/632 MATCH, source URLs + "
     "timestamps + methodology bound",
     "test": "python3 tools/a01_original_evidence_package.py",
     "expected": "all original payloads verifiable", "actual":
     "632/632 sha256 MATCH, 0 missing/mismatch",
     "artifact": "evidence/a01_original_staging_evidence_2026-12-03.json",
     "blocker": "none", "owner": "Agent-1", "status":
     "READY_FOR_INDEPENDENT_REVIEW"},
    {"id": "A02", "finding": "44 rebuilds / 15,424 observations not "
     "independently reproduced",
     "severity": "HIGH", "root_cause": "rebuilds only run in-place",
     "corrective": "isolated staging copy /tmp/a02_verify; all 44 "
     "sessions rebuilt; row-level 11-field comparison",
     "test": "python3 tools/a02_rebuild_reconciliation.py",
     "expected": "exact reproduction", "actual":
     "15,498 row comparisons, 0 field differences, 0 identity "
     "mismatches",
     "artifact": "evidence/a02_rebuild_reconciliation_2026-12-03.json",
     "blocker": "none", "owner": "Agent-1", "status":
     "READY_FOR_INDEPENDENT_REVIEW"},
    {"id": "A03", "finding": "8,947 corroborations + 2,152/33/119 "
     "not re-derived from source bytes",
     "severity": "HIGH", "root_cause": "prior verification compared "
     "exports, not original payloads",
     "corrective": "tools/a03_turnover_reconciliation.py — turnover "
     "re-derived from raw/nepse_official_today_price payload "
     "totalTradedValue, Decimal-exact, evidence sha256 + sidecar "
     "join verified; sidecar bound to agent8 blob/commit "
     "7291ce41 sha256 ff578749…",
     "test": "python3 tools/a03_turnover_reconciliation.py",
     "expected": "all corroborations reproduce", "actual":
     "8,947/8,947 OK vs source bytes; p340 counts reproduced "
     "exactly (2152/33/119 match=true)",
     "artifact": "evidence/a03_turnover_reconciliation_2026-12-03.json",
     "blocker": "none", "owner": "Agent-1", "status":
     "READY_FOR_INDEPENDENT_REVIEW"},
    {"id": "A04", "finding": "both pinned consumers rejected the "
     "actual P341 handoff",
     "severity": "HIGH", "root_cause": "raw CSV not a declared "
     "payload artifact; no versioned contract",
     "corrective": "RESOLVED IN SUCCESSOR — Agent-8 @8ca2f902 "
     "(corroboration/1 schema, typed table corroboration_p341 "
     "8,947 rows, verify-db, idempotent, tamper/digest rejects) + "
     "Agent-9 @ceffaa73/66e70d70 (real bundle import 20 tables/"
     "549,805 rows, gen switch s->r->rollback->s, VERIFY-OK, API "
     "readback 2,490 NBL rows)",
     "test": "see producer artifacts",
     "expected": "versioned package accepted by both consumers",
     "actual": "both consumers executed real package; rejections "
     "reproduced and explained (undeclared payload ignored, bad "
     "bundle_id, missing digest, tampered payload, live_chain "
     "approval gate — all correct fail-closed)",
     "artifact": ("md-agent8-release evidence/"
                  "l4_t09_p341_import_2026-12-03.json; "
                  "agent9 deploy/staging/evidence/"
                  "p341_actual_import_2026-12-03.json"),
     "blocker": "none", "owner": "Agent-8/Agent-9 (executed); "
     "Agent-1 verifies", "status":
     "RESOLVED_IN_SUCCESSOR — pending Agent-11 confirmation"},
    {"id": "A05", "finding": "unit tests could hit live providers",
     "severity": "MEDIUM", "root_cause": "no network guard in "
     "test module",
     "corrective": "setUpModule/tearDownModule socket.connect "
     "block in test_continuous_ingest.py; optional live tests "
     "separated behind NEPSE_LIVE_TESTS=1",
     "test": "python3 -m unittest test_continuous_ingest",
     "expected": "pass with zero network", "actual":
     "79 tests OK (78 pass + 1 skipped live) under hard-blocked "
     "socket.connect; REQUEST_TIMEOUT=30/MAX_RETRIES=3/"
     "BACKOFF_S=2.0 bounds",
     "artifact": "test_continuous_ingest.py @HEAD",
     "blocker": "none", "owner": "Agent-1", "status":
     "READY_FOR_INDEPENDENT_REVIEW"},
    {"id": "A06", "finding": "successor findings not mapped to "
     "closures", "severity": "MEDIUM",
     "root_cause": "no regression matrix across PR chain",
     "corrective": "this artifact — per-item resolution commits "
     "edca9e11 -> 9c6a47b5 -> 95f25dee -> HEAD",
     "test": "n/a (mapping)", "expected": "every finding has "
     "exact closure evidence", "actual": "see matrix",
     "artifact": "this file", "blocker": "none", "owner":
     "Agent-1", "status": "READY_FOR_INDEPENDENT_REVIEW"},
    {"id": "A07", "finding": "no complete H01-H100 matrix",
     "severity": "HIGH", "root_cause": "H-register distributed "
     "across task prompts; no single artifact",
     "corrective": "h_matrix below — documented cases enumerated; "
     "H01-H84 suite-coverage row flagged for Agent-11 ID "
     "reconciliation",
     "test": "python3 -m unittest discover",
     "expected": "requirement-level traceability", "actual":
     "see h_matrix", "artifact": "this file",
     "blocker": "canonical H01-H84 ID list resides in task prompt "
     "chain — Agent-11 to reconcile",
     "owner": "Agent-11", "status":
     "PARTIAL — awaiting canonical register"}]

H_MATRIX = [
    # documented hardening cases from P333-P342 prompts
    {"id": "H85", "case": "conflicting/duplicated tape contracts",
     "severity": "HIGH", "root_cause": "dup contractIds aggregated",
     "fix_commit": "d5328ac9", "test":
     "test_continuous_ingest dup/quarantine cases",
     "expected": "quarantine or dedup before aggregation",
     "actual": "PASS — identical counted once, conflicting "
     "QUARANTINED", "artifact_sha256": "see p335 evidence",
     "blocker": "none", "owner": "Agent-1",
     "status": "VERIFIED_COMPLETE"},
    {"id": "H86", "case": "source hash mismatch",
     "severity": "HIGH", "root_cause": "tampered raw undetected",
     "fix_commit": "d5328ac9", "test": "hash-mismatch rebuild "
     "blocked", "expected": "classification blocked",
     "actual": "PASS — rebuild error hash_mismatch, no candidates",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H87", "case": "session finality / incomplete session",
     "severity": "HIGH", "root_cause": "intraday rows treated "
     "final", "fix_commit": "d5328ac9+95f25dee", "test":
     "INCOMPLETE_SESSION exclusion + VERIFIED_POST_CLOSE gate",
     "expected": "non-final excluded from bundles",
     "actual": "PASS — 12-03 intraday marked, post-close verified",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H88", "case": "manifest entries outside raw glob",
     "severity": "MEDIUM", "root_cause": "presence-only verify",
     "fix_commit": "d5328ac9", "test": "verify_stored full "
     "hash+length", "expected": "all manifest entries verified",
     "actual": "PASS", "artifact_sha256": "n/a", "blocker":
     "none", "owner": "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H89", "case": "externally pinnable manifest digest",
     "severity": "MEDIUM", "root_cause": "no external pin",
     "fix_commit": "d5328ac9", "test":
     "verify --expect-manifest-sha256", "expected": "mismatch "
     "reported", "actual": "PASS — manifest_digest_mismatch "
     "reported correctly", "artifact_sha256": "n/a",
     "blocker": "none", "owner": "Agent-1",
     "status": "VERIFIED_COMPLETE"},
    {"id": "H90", "case": "corrupt file blocks reconcile",
     "severity": "HIGH", "root_cause": "silent agreement",
     "fix_commit": "edca9e11", "test": "corrupt stored file",
     "expected": "reconcile surfaces hash problems",
     "actual": "PASS", "artifact_sha256": "n/a", "blocker":
     "none", "owner": "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H91", "case": "bundle export gate",
     "severity": "HIGH", "root_cause": "incomplete sessions "
     "exportable", "fix_commit": "d5328ac9", "test": "bundle "
     "rejects non-final", "expected": "gate enforced",
     "actual": "PASS", "artifact_sha256": "n/a", "blocker":
     "none", "owner": "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H92", "case": "(reserved/unnumbered in prompts)",
     "severity": "INFO", "root_cause": "n/a", "fix_commit": "n/a",
     "test": "n/a", "expected": "n/a", "actual": "n/a",
     "artifact_sha256": "n/a", "blocker": "canonical register "
     "needed", "owner": "Agent-11", "status": "UNRESOLVED_ID"},
    {"id": "H93", "case": "A: official OHLCV exists, tape missing",
     "severity": "HIGH", "root_cause": "missing corroboration "
     "silent", "fix_commit": "edca9e11", "test": "p334 "
     "independent_corroboration=ABSENT", "expected": "explicit "
     "restriction", "actual": "PASS", "artifact_sha256": "n/a",
     "blocker": "none", "owner": "Agent-1",
     "status": "VERIFIED_COMPLETE"},
    {"id": "H94", "case": "B: CA evidence file missing",
     "severity": "HIGH", "root_cause": "absence treated as "
     "clearance", "fix_commit": "edca9e11", "test":
     "UNKNOWN_CA_COVERAGE", "expected": "unknown not clear",
     "actual": "PASS", "artifact_sha256": "n/a", "blocker":
     "none", "owner": "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H95", "case": "C: negative turnover",
     "severity": "HIGH", "root_cause": "accepted", "fix_commit":
     "edca9e11", "test": "NEGATIVE_TURNOVER quarantine",
     "expected": "rejected", "actual": "PASS",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H96", "case": "D: fractional txn count",
     "severity": "HIGH", "root_cause": "accepted",
     "fix_commit": "edca9e11", "test": "INVALID_TXN_COUNT",
     "expected": "rejected", "actual": "PASS",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H97", "case": "E: missing business date",
     "severity": "MEDIUM", "root_cause": "accepted",
     "fix_commit": "edca9e11", "test": "MISSING_BUSINESS_DATE",
     "expected": "incomplete evidence", "actual": "PASS",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H98", "case": "F: date absent from calendar",
     "severity": "HIGH", "root_cause": "treated as trading",
     "fix_commit": "edca9e11+9c6a47b5", "test":
     "NOT_IN_CALENDAR->MISSING_EVIDENCE; 11-29 stays unresolved",
     "expected": "session eligibility restricted",
     "actual": "PASS — verified live on 11-29", "artifact_sha256":
     "n/a", "blocker": "external evidence for 11-29",
     "owner": "external", "status": "VERIFIED_COMPLETE"},
    {"id": "H99", "case": "G: archive directory relocated",
     "severity": "MEDIUM", "root_cause": "absolute paths",
     "fix_commit": "edca9e11", "test": "NEPSE_STAGING_ROOT "
     "portable roots", "expected": "portable execution",
     "actual": "PASS — A02 rebuild used relocated root",
     "artifact_sha256": "n/a", "blocker": "none", "owner":
     "Agent-1", "status": "VERIFIED_COMPLETE"},
    {"id": "H100", "case": "H/J: tape contract conflicts + "
     "Agent-7 quarantined txn in tape",
     "severity": "HIGH", "root_cause": "quarantined txns "
     "contributed", "fix_commit": "edca9e11",
     "test": "EXTERNAL_QUARANTINE zero contribution",
     "expected": "no aggregate contribution",
     "actual": "PASS", "artifact_sha256": "n/a", "blocker":
     "none", "owner": "Agent-1", "status":
     "VERIFIED_COMPLETE"},
    {"id": "H01-H84", "case": "earlier hardening cases "
     "(P319-P334)", "severity": "HIGH",
     "root_cause": "distributed across prompts",
     "fix_commit": "see per-round commits d5328ac9/edca9e11/"
     "9c6a47b5/95f25dee", "test":
     "python3 -m unittest discover (831 tests)",
     "expected": "all cases covered", "actual":
     "suite green on exact heads; per-case evidence in "
     "p31x-p34x artifacts", "artifact_sha256": "n/a",
     "blocker": "canonical H-ID register needed for row-level "
     "traceability", "owner": "Agent-11",
     "status": "COVERED_BY_SUITE — ID mapping pending"}]


def main():
    arts = {}
    for a in A_ITEMS:
        p = ROOT / a["artifact"] if not a["artifact"].startswith(
            ("md-", "agent9", "test_", "see", "this")) else None
        if p and Path(p).exists():
            arts[a["id"]] = {"path": a["artifact"],
                             "sha256": sha(p)}
    for h in H_MATRIX:
        pass
    pkg = {
        "artifact": "a06_a07_successor_regression_acceptance",
        "generated": "2026-12-03",
        "baseline_chain": {
            "PR66": "edca9e11", "PR73": "9c6a47b5",
            "PR75": "95f25dee",
            "current_branch": "agent1/p353-p360-final-data-"
                              "certification",
            "head_at_generation": head()},
        "a_items": A_ITEMS,
        "h_matrix": H_MATRIX,
        "artifact_digests_sha256": arts,
        "new_evidence_digests": {
            f: sha(ROOT / f) for f in [
                "evidence/a01_original_staging_evidence_2026-12-03.json",
                "evidence/a02_rebuild_reconciliation_2026-12-03.json",
                "evidence/a03_turnover_reconciliation_2026-12-03.json"]},
        "successor_resolutions": {
            "p352_rehearsal_defects": "RESOLVED upstream agent9 "
                "c11c429c — verified 31/31 (P353)",
            "p341_consumer_rejection": "RESOLVED agent8 8ca2f902 + "
                "agent9 ceffaa73 — real import executed (A04)",
            "p355_ca_resolution": "ADOPTED agent8 T08 "
                "tools/p349_p350_crosswalk.py — 8,014 authoritative",
            "test_network_guard": "added this commit (A05)"},
        "remaining_blockers": [
            "2026-11-29 session evidence (external)",
            "canonical H01-H84 ID register (Agent-11)",
            "suspension registry + CA ex-dates (external/Agent-4)",
            "owner release-gate signature (human)"],
        "financial_declaration": {
            "development_usd": 0, "operating_usd": 0,
            "paid_services": "NONE", "production_ai": "DISABLED"},
        "admitted_records": 0,
        "status": "READY_FOR_INDEPENDENT_REVIEW",
        "self_approval": "NONE"}
    OUT.write_text(json.dumps(pkg, indent=1) + "\n")
    print("written", OUT)


if __name__ == "__main__":
    main()
