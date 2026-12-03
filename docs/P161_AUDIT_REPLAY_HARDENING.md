# P161 — P160 Audit/Replay Integrity Hardening

Date: 2026-12-01 · Branch: `research/v301-master-admission` · Read-only · `admitted_records=0`

Hardens `tools/p160_record_admission_audit.py` against three
independently identified defects. No P159 admission-policy changes; the
auditor remains strictly read-only.

## P161.1 — Orphan approval fail-closed

**Defect:** orphaned, malformed or unexpected-kind files in
`evidence/record_approvals/` were appended to `global.problems` but
never changed `global.status`, so `audit` exited 0 and could report a
nonzero `admitted_records`.

**Fix:**
- Any orphan artifact → `global.status = INCONSISTENT` (unless already
  worse), problems recorded with `:unexpected_kind` suffix for
  wrong-kind/unparseable files.
- `admitted_records` is now nonzero only when `global.status == "OK"`
  AND every reported RELEASED record verifies.
- The same orphan scan now also runs in `replay` — orphans produce
  `orphaned_approval_artifact` diffs → `DIVERGENT`.
- Malformed (non-dict) report record entries are likewise global
  `INCONSISTENT`, not merely record-level.

## P161.2 — Historical replay selection

**Defect:** `replay --stamp S` ignored `S` and always replayed the
lexically latest report.

**Fix:** `_find_report_for_replay` — an explicit stamp selects exactly
`evidence/release_record_admission_<stamp>.json`; a missing target
returns `UNVERIFIABLE` with `release_report_missing:stamp=<S>` and
nonzero exit. No substitution of another report is possible.

Note (verified by test): record approvals are **evidence-scoped, not
stamp-scoped** — `evidence_sha256` binds rule version + request +
tier-report hash + assignment hashes + the record's evidence object.
Two stamps over identical tiers share approval validity, so replaying
an older report after newer approvals exist legitimately reports
`DIVERGENT` (the older BLOCKED state is no longer reproducible). This
is correct fail-closed behavior, not a bug.

## P161.3 — Decision-log verification in replay

**Defect:** `replay` never inspected `release_record_decisions_<stamp>.jsonl`.

**Fix:** replay now runs `_check_decision_log` (JSONL parse, per-line
`record_hash` recomputation, `prev_record_hash` chain continuity,
duplicate detection, RELEASED coverage) and performs a three-way
state comparison — decision log vs reconstructed decisions vs committed
report (`decision_log_state_mismatch`,
`decision_log_report_state_mismatch`, `decision_log_unknown_record`).
Log problems become diffs; a missing log yields `INCOMPLETE`, all other
log defects yield `DIVERGENT` — never `RECONCILED`.

## Additional hardening

- Duplicate keys in the report are detected before dict construction —
  no silent collapse (`duplicate_report_record` diff / report-level
  flag in audit).
- Wrong `kind`, non-list `records`, non-dict report, and non-dict record
  entries all fail closed in both commands.
- `admitted_records` is 0 whenever global integrity is not OK, in both
  audit and replay outputs.
- Determerminism and read-only behavior preserved: identical inputs →
  identical outputs; no write path to gate artifacts.

## Tests — `test_p160_record_admission_audit.py` (35 tests, was 16)

New classes: `P161OrphanFailClosed` (5), `P161ReplayStampSelection` (3),
`P161ReplayDecisionLog` (7), `P161ReportRobustness` (5), plus all prior
P160 adversarial cases still green.

Fixture outputs regenerated under `fixtures/p160_audit/`
(`audit_report.json`, `replay_report.json`) — audit rc=0,
replay rc=0 / RECONCILED on `fixtures/p159_mixed_batch/`.

## Boundaries

P154–P159 behavior unchanged; Agent-4's P158 pipeline and Agents 1/2
assignments untouched; no records admitted, no lifecycle promotions, no
fabricated approvals; no merges.
