#!/usr/bin/env python3
"""P360 — final independent acceptance package (Agent-11 submission).

Emits the requirement-level matrix for P348-P360 plus the repaired
P352/P353 evidence chain, exact commits, digests and blockers.
This artifact SUBMITS for independent review — it does not self-approve.
"""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evidence/p360_final_acceptance_package_2026-12-03.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def head():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def main():
    matrix = [
        {"task": "P348", "title": "continuous daily data reliability",
         "status": "SYNTHETIC_TEST_PASS",
         "evidence": ["tools/continuous_ingest.py hardening",
                      "test_continuous_ingest 78/78",
                      "real staging rebuild verified"],
         "notes": "revision ordering, invalid-newest fallback, "
                  "dedupe, day lock, post-close completeness gate"},
        {"task": "P349", "title": "suspension/lifecycle recovery",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p349_lifecycle_status_reconciliation_2026-12-03.json",
                      "evidence/captures/p349_2026-12-03/"],
         "notes": "official API captures; 11,743 reassessed; gates "
                  "remain open honestly"},
        {"task": "P350", "title": "record-level factual certification",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p350_record_factual_certification_2026-12-03.json"],
         "notes": "superseded counts by P355 resolution"},
        {"task": "P351", "title": "turnover integration",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p351_turnover_integration_2026-12-03.json"]},
        {"task": "P352", "title": "daily pipeline release acceptance",
         "status": "INTEGRATION_PASS",
         "evidence": ["evidence/p353/ (rehearsal re-run)"],
         "notes": "superseded evidence repaired under P353"},
        {"task": "P353", "title": "P352 acceptance evidence repair",
         "status": "READY_FOR_INDEPENDENT_REVIEW",
         "evidence": ["evidence/p353_p352_acceptance_repair_2026-12-03.json",
                      "evidence/p353/"],
         "notes": "all four review issues remediated; rehearsal "
                  "independently reproduced 31/31 at consumer "
                  "82af1459; missing/altered/wrong-digest/stale "
                  "rejections executed"},
        {"task": "P354", "title": "certification gate reconciliation",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p354_certification_crosswalk_2026-12-03.csv",
                      "evidence/p354_certification_crosswalk_2026-12-03.json"],
         "notes": "11,743 rows x 10 explicit dimensions; 0 "
                  "FULLY_CERTIFIED; bypass analysis quantified"},
        {"task": "P355", "title": "CA conflict resolution",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p355_ca_window_conflict_resolution_2026-12-03.json"],
         "notes": "440 zero-distribution conflicts upgraded; 667 "
                  "remain restricted (619 nonzero + 48 uncertain)"},
        {"task": "P356", "title": "lifecycle/suspension recovery",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p356_lifecycle_suspension_package_2026-12-03.json",
                      "evidence/p356_security_lifecycle_intervals_2026-12-03.csv",
                      "evidence/captures/p356_2026-12-03/"],
         "notes": "431 symbols classified; WNLB suspension bracketed; "
                  "no fabricated intervals"},
        {"task": "P357", "title": "latest session certification",
         "status": "BLOCKED_EXTERNAL",
         "evidence": ["staging report_2026-11-29.json (fresh retry)",
                      "checkpoint.json"],
         "notes": "11-29 retried 2026-12-03: official INVALID_PAYLOAD, "
                  "sharesansar 0 rows, yonepse PROVIDER_OUTAGE — "
                  "remains MISSING_EVIDENCE/NOT_IN_CALENDAR; 12-03 "
                  "verified_open CONFIRMED_TRADING"},
        {"task": "P358", "title": "turnover coverage reconciliation",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p358_turnover_coverage_reconciliation_2026-12-03.json"],
         "notes": "denominators kept separate; Agent-6 @3cc0fe53 "
                  "consumer executed"},
        {"task": "P359", "title": "release candidate preparation",
         "status": "READY_FOR_REVIEW",
         "evidence": ["evidence/p359_release_candidate_manifest_2026-12-03.json"],
         "notes": "8,014 owner-pending / 3,062 reference-only / "
                  "667 restricted / 0 certified"},
        {"task": "P360", "title": "final independent acceptance",
         "status": "READY_FOR_INDEPENDENT_REVIEW",
         "evidence": ["this artifact"],
         "notes": "submission only — no self-approval"}]

    pkg = {
        "artifact": "p360_final_acceptance_package",
        "generated": "2026-12-03",
        "baseline_pr": "#75 @95f25dee6ace89c27c72efdf56b0e5ebc57a32d6",
        "branch": "agent1/p353-p360-final-data-certification",
        "head_at_generation": head(),
        "requirement_matrix": matrix,
        "certification_state_after_p355": {
            "cohort": 11743,
            "factually_eligible_owner_pending": 8014,
            "reference_only_non_equity": 3062,
            "restricted": 667,
            "fully_certified": 0,
            "owner_authorization": "NOT_GRANTED",
            "production_admission": "BLOCKED",
            "admitted_records": 0},
        "tested_commits": {
            "producer_agent8_release": "6ce240a745bc2fcf704b10d941763c82afdcc0cc",
            "consumer_agent9": "82af14592d4e519161cae83fb4f88e66be85b561",
            "rehearsal_script_sha256": sha(
                "/private/tmp/agent9-wt/scripts/release_rehearsal.py"),
            "note": ("evidence-only commits on this branch are "
                     "subsequent to tested source commits; hashes "
                     "bound in p353 repair manifest")},
        "evidence_digests_sha256": {
            f.name: sha(f) for f in sorted(
                (ROOT / "evidence").glob("p35[3-9]*2026-12-03*"))},
        "remaining_blockers": [
            {"item": "2026-11-29 session status", "owner": "external "
             "evidence (official payload invalid, floorsheet 404)",
             "status": "BLOCKED_EXTERNAL"},
            {"item": "historical suspension registry", "owner":
             "NEPSE/Agent-3", "status": "UNVERIFIED — notices only "
             "cover recent events"},
            {"item": "CA ex-dates/adjustment factors", "owner":
             "Agent-4 OCR + issuer docs", "status": "DECLARED_"
             "UNATTESTED persists"},
            {"item": "127,777 missing turnover", "owner":
             "no authorized source", "status": "BLOCKED_EXTERNAL"},
            {"item": "owner release-gate signature", "owner":
             "human owner", "status": "NOT_GRANTED"}],
        "reproducible_commands": [
            "python3 tools/p354_certification_crosswalk.py",
            "python3 tools/p355_ca_conflict_resolution.py",
            "python3 tools/p356_lifecycle_suspension_package.py",
            "python3 tools/p358_turnover_coverage_reconciliation.py",
            "python3 tools/p359_release_candidate.py",
            "python3 -m unittest test_continuous_ingest",
            "python3 -m unittest discover"],
        "financial_declaration": {
            "additional_development_expenditure_usd": 0,
            "additional_monthly_operating_expenditure_usd": 0,
            "paid_services_activated": "NONE",
            "licensing_restrictions": "DOCUMENTED",
            "financial_blockers": "NONE",
            "production_ai_recommendations": "DISABLED"},
        "mandatory_restrictions_check": {
            "pr75_baseline_preserved": True,
            "no_fabricated_factual_eligibility": True,
            "no_unauthorized_calendar_changes": True,
            "no_unauthorized_correction_admission": True,
            "no_ca_clearance_assumptions": True,
            "no_production_activation": True,
            "admitted_records": 0},
        "status": "READY_FOR_INDEPENDENT_REVIEW",
        "self_approval": "NONE — submission to Agent-11 / ChatGPT Work"}
    OUT.write_text(json.dumps(pkg, indent=1) + "\n")
    print("written", OUT)


if __name__ == "__main__":
    main()
