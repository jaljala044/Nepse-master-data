# Release Handoff — Canonical Release Engine (Agent 8 / PR #45)

For independent review (ChatGPT Work). Read-only handoff; nothing here
self-approves or activates a release.

## Artifacts

| Artifact | Path | Verification |
|---|---|---|
| Release engine | `tools/canonical_release.py` | `python3 -m unittest test_canonical_release` (22 tests) |
| Adversarial tests | `test_canonical_release.py` | same |
| Dependency registry | `evidence/release_dependency_registry_2026-12-02.json` | exact SHAs + artifact SHA-256s |
| Latest candidate | `releases/generations/rel-2026-12-02h/` (gitignored) | `manifest.json` + `scanner_manifest.json` |
| Acceptance report | `evidence/release_acceptance_report_2026-12-02h.json` | derived gates only |
| Security coverage ledger | `evidence/release_security_coverage_2026-12-02h.csv` | complete, untruncated |
| Duplicate reconciliation | `<gen>/held/duplicate_reconciliation.json` | 37,699 groups: identical=37,699, conflicting=0 |

## Reproduce

```bash
# rebuild candidate deterministically
python3 tools/canonical_release.py --root . build \
  --admission evidence/release_admission_2026-11-29.json \
  --stamp <new-stamp> --out releases
# deep verification (live approval chain + frozen record digests)
python3 tools/canonical_release.py --root . verify releases/generations/<gen>
# scanner contract checks
python3 tools/canonical_release.py --root . contract releases/generations/<gen>
# acceptance report + coverage ledger
python3 tools/canonical_release.py --root . acceptance \
  releases/generations/<gen> --stamp <stamp>
# synthetic end-to-end rehearsal (isolated temp dir)
python3 tools/canonical_release.py --root . rehearsal
```

## Invariants reviewers should check

- Canonical rows: `trade_date >= 2015-01-01` only; 2011–2014 hard-excluded
  at build (1,725 admitted in-window records dropped in rel-2026-12-02h);
  pre-2011 → `archive_pre2011` only.
- Admission: only keys embedded in `release_admission_*.json` (or
  hash-bound tier-A assignment fallback). Business-key match alone
  never authorizes — row digests + source artifact hashes are frozen
  in the manifest and re-verified live.
- Activation: requires valid approval chain + no revocation +
  manifest/file digests + O_EXCL lock; stale/already-active/unauthorized
  all rejected. Rollback revalidates the target generation.
- Dataset partitions carry `admission_state`: APPROVED only for
  authenticated-admission OHLCV; RESEARCH_ONLY for verified producers;
  BLOCKED/REFERENCE_BOUND where producers are absent or reference-only.
- Identity-domain release remains BLOCKED_APPROVAL until Agent 3's
  P166 approvals exist and verify — reviewer authentication is
  hash-binding + human artifact, no signing infrastructure yet.

## Known limits

- `broker_aggregates` producer is gitignored/local-only → unavailable.
- Warmup uses contiguous trailing eligible sessions (50/150/200), not
  raw counts.
- No canonical activation performed or permitted by this engine.
