# Release Handoff — Canonical Release Engine (Agent 8 / PR #45)

For independent review (ChatGPT Work). Read-only handoff; nothing here
self-approves or activates a release.

## Artifacts

| Artifact | Path | Verification |
|---|---|---|
| Release engine | `tools/canonical_release.py` | `python3 -m unittest test_canonical_release` (30 tests) |
| Adversarial tests | `test_canonical_release.py` | same |
| Dependency registry | `evidence/release_dependency_registry_2026-12-02.json` | 20 deps, PRs #35–#53; full SHAs + artifact SHA-256s; local artifacts byte-verified at build |
| P166 verifier (vendored, PR #44 @ `3f0a0f58`) | `tools/p166_admission_integration.py` | HMAC/P154 scheme, P156 external keyring |
| P165 requests (vendored, PR #43/44) | `evidence/p165_admission_requests.json` | 30 identity admission requests |
| P169 requests (vendored, PR #51 @ `5dd83d47`) | `evidence/p169_admission_requests_v2_2026-12-02.json` | 118 requests, p169.v1 + evidence_sha256; supersedes P168 same ids |
| P170 classification (vendored, PR #52 @ `ca3ea601`) | `evidence/p170_instrument_classification_2026-12-02.json` | 490 ordinary_equity, 0 unclassified; RESEARCH_ONLY |
| P167 reference universe (vendored, PR #47 @ `89b22557`) | `evidence/p167_security_reference_handoffs_2026-12-02.json` | 952 symbols, REFERENCE_BOUND only |
| P315 reconciliation | `evidence/p315_candidate_reconciliation_v2_2026-12-02.json` | 35,527 complete + 11,911 unresolved, admitted=0 |
| P316/P317/P318 (vendored, PR #46 @ `673045ad`) | `evidence/p316_*.json`, `p317_*.json/csv`, `p318_*.json` | quarantine triage, June-26 adjudication, field certifications |
| Agent-4 CA engine (vendored, PR #48 @ `bb9b97c9`) | `evidence/p_agent4_*.json/.csv/.jsonl` | consolidated CA events, 291 price-basis decisions |
| Agent-7 gates (vendored, PR #50 @ `d2536fd7`) | `evidence/t0*.json`, `t05_*` | eligibility gates FAIL_CLOSED, intraday index |
| Agent-3 P171 (vendored, PR #53 @ `140eea51`) | `evidence/p171_*.json` | 577k row scan, unresolved register, consumer tests |
| Record certification | `evidence/canonical_record_certification_2026-12-02o.csv` + summary | 211,311 rows × hardened dims; 0 eligible |
| Review queue | `evidence/release_review_queue_2026-12-02o.json` | deduplicated human decisions |
| Consumer integration | `evidence/agent9_manifest_v2_integration_2026-12-02o.json`, `agent2_scanner_eligibility_integration_2026-12-02o.json` | real dry-run + fixture tests |
| Latest candidate | `releases/generations/rel-2026-12-02n/` (gitignored) | `manifest.json` + `scanner_manifest.json` |
| Acceptance report | `evidence/release_acceptance_report_2026-12-02o.json` | derived gates + separated readiness states |
| Security coverage ledger | `evidence/release_security_coverage_2026-12-02o.csv` | complete, untruncated |
| Coverage gap ledger | `evidence/release_coverage_gaps_2026-12-02k.csv` + `_summary_*.json` | exact missing security-date lists for Agent 1 |
| Staging bundle | `evidence/staging_bundle_rel-2026-12-02n_2026-12-02n.json` | schema v2, hash-bound, consumer DRY-RUN verified |
| Duplicate reconciliation | `<gen>/held/duplicate_reconciliation.json` + `duplicate_groups.csv` | 37,699 groups, HMAC policy path |

## Reproduce

```bash
# rebuild candidate deterministically
python3 tools/canonical_release.py --root . build \
  --admission evidence/release_admission_2026-11-29.json \
  --stamp <new-stamp> --out releases
# deep verification (approval chain + frozen record digests + deps)
python3 tools/canonical_release.py --root . verify releases/generations/<gen>
# scanner contract checks
python3 tools/canonical_release.py --root . contract releases/generations/<gen>
# acceptance report + coverage ledger
python3 tools/canonical_release.py --root . acceptance \
  releases/generations/<gen> --stamp <stamp>
# coverage gap lists (Agent 1 handoff)
python3 tools/canonical_release.py --root . gaps \
  releases/generations/<gen> --stamp <stamp>
# Agent 9 staging bundle (hash-bound, research-only, schema v2)
python3 tools/canonical_release.py --root . bundle \
  releases/generations/<gen> --stamp <stamp>
# record-level certification (hardened dims, generation-bound)
python3 tools/canonical_release.py --root . certify \
  releases/generations/<gen> --stamp <stamp>
# synthetic end-to-end rehearsal (isolated temp dir)
python3 tools/canonical_release.py --root . rehearsal
```

## Invariants reviewers should check

- Canonical rows: `trade_date >= 2015-01-01` only; 2011–2014 hard-excluded
  at build; pre-2011 → `archive_pre2011` only.
- Admission: only keys embedded in `release_admission_*.json` (or
  hash-bound tier-A fallback). Row digests + source artifact hashes are
  frozen in the manifest and re-verified live — a matching business key
  never authorizes changed values.
- Identity approvals: verified ONLY by the vendored P166 HMAC verifier
  (P154 signature over canonical payload, P156 external operator
  keyring via `NEPSE_OPERATOR_KEYRING`). Unsigned approvals are rejected
  even with all metadata fields present; absent keyring →
  `KEY_UNAVAILABLE`. No approvals exist → `BLOCKED_APPROVAL`.
- Dependencies: registry binds PRs #35–#53 to full 40-char SHAs +
  artifact SHA-256s. Required deps must be locally byte-verifiable;
  delivered != accepted.
- Dataset partitions carry `admission_state`: `APPROVED` reserved for
  authenticated-admission OHLCV; `RESEARCH_ONLY` for verified producers
  (status label `research_only`, never `released`); `BLOCKED`/
  `REFERENCE_BOUND`/`unavailable` elsewhere. Missing dependencies emit
  no scanner signals.
- Duplicates: 37,699 identical groups preserved in full member ledger;
  dedup requires an HMAC-signed `duplicate_admission_policy` approval
  (P154 signature, P156 external keyring, policy_id allowlist, expiry
  + revocation checks) — `PENDING_AUTHENTICATED_POLICY`, no winners.
- Certification (A33–A36, hardened A40–A44 @ stamp p): OHLCV/volume
  compared with exact `Decimal` equality; `source_bytes` dimension
  verifies the `provenance_ref` sha256 resolves to staged payload
  bytes on disk (127,777 VERIFIED / 83,534 UNVERIFIED —
  exception_ledger/nepse_official lack staged payloads);
  `admission_authority` additionally requires the gate approval
  artifact to hash-match `approval_sha256` with APPROVED decision +
  named reviewer; naive/invalid `available_at` timestamps rejected
  (strict tz required); `raw_price_eligible` vs
  `adjusted_series_eligible` distinguished — Agent-4 PR #48 round 2
  (`24547cd5`) delivered the backward-adjustment engine but all 291
  price-basis verdicts remain HOLD (no verified ex-dates), so
  adjusted series stay UNVERIFIED.
- Human review (A46): `tools/review_queue.py` — per-request
  APPROVE/REJECT/DEFER signing into the P166/P154 HMAC envelope via
  the external `NEPSE_OPERATOR_KEYRING`; `verify` re-checks all
  signed decisions; `keyring-init` prints operator setup. No
  approvals generated by the engine.
- Consumer acceptance (A45): real DuckDB import of the schema-v2
  bundle verified — 20 tables / 549,804 rows, generation switching,
  rollback marker, mid-transaction failure → 0 partial tables,
  tampered payload REJECT, scanner `assess()` and Agent-3 PR #545
  PIT gates both reject uncertified records.
  Evidence: `evidence/consumer_acceptance_2026-12-02p.json`.
- Readiness (A38): acceptance reports separate BUILD_PASS /
  INTEGRITY_PASS / DATA_CERTIFICATION_PASS / SCANNER_READY /
  BACKTEST_READY / PRODUCTION_READY; overall is
  `BLOCKED_PENDING_DEPENDENCIES` — never a single "accepted" flag.
- Extended universe (PR #47, 952 symbols): REFERENCE_BOUND; tradable
  universe and coverage denominators unchanged.
- P315 candidates (PR #46): 35,527 complete-consensus + 11,911
  unresolved pairs reconciled (`p315_candidate_reconciliation_v2`),
  `admitted_records=0` — P317 reassessment: 0 genuinely new keys.
- June-26 quarantine: P318 adjudicated all 359 official observations
  (267 admission candidates / 18 corrections / 74 holds) — pending
  release gate; record-level detail artifact not yet committed by
  Agent 1 (AWAITING_DETAIL_ARTIFACT).

## Known limits

- `broker_aggregates` producer is gitignored/local-only → `unavailable`.
- Coverage-gap classification uses the bulk-candidate floorsheet tape
  only; `no_transaction_evidence_unresolved` is NOT a confirmed
  non-trading session — a complete transaction tape is required.
- Zero securities currently satisfy contiguous 200-session warmup —
  see gap summary histogram; driven by lifecycle windows shorter than
  200 sessions plus unresolved gaps.
- No canonical activation performed or permitted by this engine.
