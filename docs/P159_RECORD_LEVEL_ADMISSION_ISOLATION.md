# P159 — Record-Level Admission Isolation & Independent Release Decisions

Date: 2026-12-01 · Branch: `research/v301-master-admission` · `admitted_records=0`

## What changed

P157 enforced evidence verification **tree-wide**: one tampered capture
blocked the entire `apply`. P159 adds a second, granular release path —
`release_gate.py apply-records` — where **every tier-A record receives an
independent, cryptographically bound decision**, while shared
trust-configuration failures still fail the whole run.

The strict batch path (`apply`) is unchanged: all-or-nothing evidence
gate + single batch approval. Operators choose per need; neither path
admits without the full chain.

## Per-record decision model

For each `A_VERIFIED_PENDING_RELEASE` candidate:

1. `record_sha256` = SHA-256 of canonical `{kind, key}` — stable record ID.
2. `evidence_sha256` = SHA-256 of canonical `{rule_version, request_sha,
   tier_report_sha, tier_assignments, key, full source evidence object}`
   — binds the **exact** tier-report row/record, not just the key.
3. Approval lookup: `evidence/record_approvals/<record_sha256>.json` must
   contain `kind=release_record_approval`, matching `record_sha256`,
   `evidence_sha256`, `request_sha256`, `rule_version=p159.v1`,
   `decision=APPROVED`, reviewer, tz-aware non-future `decided_at`,
   rationale. **Any mismatch → `BLOCKED_APPROVAL` with named reason.**
4. Duplicate record keys → `BLOCKED_PROVENANCE` (`duplicate_record_key`) —
   the same identity can never be released twice.
5. Valid → `RELEASED` (artifact emission is the release act); invalid →
   preserved with reasons. Non-tier-A records are non-candidates
   (`non_candidate_tiers` counts) — never silently admitted.

## Global vs isolated failures

| Failure | Scope |
|---|---|
| No release request / bad batch approval / tier-report hash changed since request / unreadable or corrupt keyring / assignment hash mismatch | **Global** — `admitted=0`, `release_state=BLOCKED_*` |
| Missing/invalid/stale per-record approval, duplicate key | **Per-record** — that record `BLOCKED_*`, others unaffected |
| Bad/tampered/unverifiable **capture** | **Per-capture** — recorded in `capture_evidence.blocked`; cannot be cited as evidence; does NOT contaminate unrelated tier-A records (captures are not referenced by tier-A keys) |

The batch `apply` retains P157 semantics: the same bad capture blocks the
whole run — strict mode preserved.

## Stale-approval invalidation

- Evidence change (tier row edit) → `evidence_sha256` changes → old
  approval mismatches → `BLOCKED_APPROVAL`.
- New release request → `request_sha256` changes → stale approvals fail.
- Rule-version change → `rule_version_mismatch`.
- Tier-report tampering after request → **new check added to BOTH
  `apply` and `apply_records`**: `sha256(tiers_path)` must equal the
  request-bound hash (`tier_report_hash_changed_since_request`). This
  closes a real gap: previously the tiers file was re-read without
  re-verifying its hash at apply time.

## Outputs

- `evidence/release_record_admission_<stamp>.json` (schema v3):
  per-record decisions with `record_sha256`, `evidence_sha256`,
  `approval_sha256`, reviewer, reasons, states; deterministic counts
  `{candidates, released, blocked_approval, blocked_captures,
  non_candidate_tiers}`; `capture_evidence` summary; batch approval hash.
- `evidence/release_record_decisions_<stamp>.jsonl` — hash-chained
  per-record decision log (tamper-evident via `prev_record_hash` /
  `record_hash`; not claimed immutable).

## Fixture & report

`fixtures/p159_mixed_batch/` — synthetic 3-record batch (2 tier-A, 1
tier-D), batch approval, per-record approval for record 1 only.
Regenerate report:

```
python3 tools/release_gate.py apply-records \
  --root fixtures/p159_mixed_batch --stamp fixture \
  --captures-root fixtures/p159_mixed_batch/no_captures
```

Committed outputs: `evidence/p159_mixed_batch_fixture_report_2026-12-01.json`
(1 RELEASED / 1 BLOCKED_APPROVAL / 1 non-candidate) and
`evidence/p159_mixed_batch_decision_log_2026-12-01.jsonl`.

## Tests — `test_p159_record_level_admission.py` (15 tests)

Mixed batch isolation, batch-approval-insufficient, both-approved,
stale approval after evidence change, tier-report tamper (global),
approval replay across records, duplicate keys, malformed/REJECTED/
missing-reviewer/future-date approvals, bad-capture isolation, corrupt
keyring global fail, missing keyring per-capture isolation, CLI
`apply-records` end-to-end, strict `apply` unchanged.

## Boundaries

Authenticity ≠ correctness ≠ identity continuity ≠ lifecycle proof ≠
approval ≠ admission — each remains a separate checked decision.
`admitted_records=0` in all fixtures; no real records, approvals or
signatures fabricated; Agent-4 P155/P158 work untouched.
