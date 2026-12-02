# Release Handoff — Canonical Release Engine (Agent 8 / PR #45)

For independent review (ChatGPT Work). Read-only handoff; nothing here
self-approves or activates a release.

## Artifacts

| Artifact | Path | Verification |
|---|---|---|
| Release engine | `tools/canonical_release.py` | `python3 -m unittest test_canonical_release` (28 tests) |
| Adversarial tests | `test_canonical_release.py` | same |
| Dependency registry | `evidence/release_dependency_registry_2026-12-02.json` | full SHAs + artifact SHA-256s; local artifacts byte-verified at build |
| P166 verifier (vendored, PR #44 @ `3f0a0f58`) | `tools/p166_admission_integration.py` | HMAC/P154 scheme, P156 external keyring |
| P165 requests (vendored, PR #43/44) | `evidence/p165_admission_requests.json` | 30 identity admission requests |
| P167 reference universe (vendored, PR #47 @ `89b22557`) | `evidence/p167_security_reference_handoffs_2026-12-02.json` | 952 symbols, REFERENCE_BOUND only |
| P315 reconciliation | `evidence/p315_candidate_reconciliation_2026-12-02.json` | 47,438 new pairs vs canonical, admitted=0 |
| Latest candidate | `releases/generations/rel-2026-12-02m/` (gitignored) | `manifest.json` + `scanner_manifest.json` |
| Acceptance report | `evidence/release_acceptance_report_2026-12-02m.json` | derived gates only |
| Security coverage ledger | `evidence/release_security_coverage_2026-12-02m.csv` | complete, untruncated (281 symbols) |
| Coverage gap ledger | `evidence/release_coverage_gaps_2026-12-02m.csv` + `_summary_*.json` | exact missing security-date lists for Agent 1 |
| Staging bundle | `evidence/staging_bundle_rel-2026-12-02m_2026-12-02m.json` | hash-bound, research-only |
| Duplicate reconciliation | `<gen>/held/duplicate_reconciliation.json` + `duplicate_groups.csv` | 37,699 groups, all source refs preserved |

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
# Agent 9 staging bundle (hash-bound, research-only)
python3 tools/canonical_release.py --root . bundle \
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
- Dependencies: registry binds PRs #35–#52 to full 40-char SHAs +
  artifact SHA-256s. Required deps must be locally byte-verifiable;
  delivered != accepted.
- Dataset partitions carry `admission_state`: `APPROVED` reserved for
  authenticated-admission OHLCV; `RESEARCH_ONLY` for verified producers
  (status label `research_only`, never `released`); `BLOCKED`/
  `REFERENCE_BOUND`/`unavailable` elsewhere. Missing dependencies emit
  no scanner signals.
- Duplicates: 37,699 identical groups preserved in full member ledger;
  dedup requires an authenticated `duplicate_admission_policy` —
  `PENDING_AUTHENTICATED_POLICY`, no winners selected.
- Extended universe (PR #47, 952 symbols): REFERENCE_BOUND; tradable
  universe and coverage denominators unchanged.
- P315 candidates (PR #46): 47,438 new symbol-date pairs reconciled,
  `admitted_records=0` — incremental potential only.

## Known limits

- `broker_aggregates` producer is gitignored/local-only → `unavailable`.
- Coverage-gap classification uses the bulk-candidate floorsheet tape
  only; `no_transaction_evidence_unresolved` is NOT a confirmed
  non-trading session — a complete transaction tape is required.
- Zero securities currently satisfy contiguous 200-session warmup —
  see gap summary histogram; driven by lifecycle windows shorter than
  200 sessions plus unresolved gaps.
- No canonical activation performed or permitted by this engine.
