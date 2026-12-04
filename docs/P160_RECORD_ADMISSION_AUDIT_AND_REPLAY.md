# P160 — Independent Record-Level Admission Audit & Replay

Date: 2026-12-01 · Branch: `research/v301-master-admission` · Read-only · `admitted_records=0`

## Purpose

`tools/p160_record_admission_audit.py` independently reconciles every
record in a P159 `release_record_admission_*.json` report against the
exact artifacts the release depended on — recomputing hashes rather
than trusting reported states. It never modifies approvals, reports or
decision logs.

## Commands

```bash
# Full audit: per-record verdicts + global integrity + decision-log chain
python3 tools/p160_record_admission_audit.py audit --root . \
    [--report evidence/release_record_admission_<stamp>.json] [--out R.json]

# Deterministic replay: reconstruct decisions from artifacts, diff report
python3 tools/p160_record_admission_audit.py replay --root . [--stamp S]
```

Exit code 0 only when audit global status is OK / replay is RECONCILED.

## What the auditor recomputes (never trusts)

- `record_sha256` from the canonical record key.
- `evidence_sha256` by re-deriving the tier-A record set from the
  request-bound tier report + hash-verified assignment CSVs, then
  re-hashing the exact source evidence object.
- Tier-report sha256 vs the request-bound value; request file presence
  and parseability; assignment hash chain.
- Per-record approval artifact at `evidence/record_approvals/<rsha>.json`
  via `release_gate.verify_record_approval` (kind, record/evidence/
  request/rule-version hashes, decision, reviewer, timestamp, rationale).
- Decision-log JSONL: per-line `record_hash` recomputation,
  `prev_record_hash` chain continuity, duplicate entries, and coverage
  of every RELEASED record.
- Report-internal duplicates; orphaned or unexpected-kind approval files.

## Verdicts

| Verdict | Meaning |
|---|---|
| `VERIFIED` | reported state reproduces exactly from artifacts |
| `INCONSISTENT` | artifacts exist but recompute differently |
| `INCOMPLETE` | required artifact missing/unreadable |
| `UNVERIFIABLE` | evidence object not derivable from bound inputs |

Global problems (request missing, tier hash mismatch, broken log chain,
orphaned approvals) are reported under `global.problems` separately
from record-level verdicts — shared integrity failures fail closed.

`admitted_records` in the audit output equals the count of RELEASED
records that are `VERIFIED`; any divergence → 0.

## Fixture results (deterministic, synthetic)

`fixtures/p159_mixed_batch/` → audit: 1 VERIFIED (sid-1), 1 INCOMPLETE
(sid-2, no approval — correctly BLOCKED_APPROVAL); replay: RECONCILED,
2 records reconstructed, 0 diffs. Committed outputs live under
`fixtures/p160_audit/` (`audit_report.json`, `replay_report.json`) —
outside `evidence/` so the repo-level `admitted_records=0` invariant
scan is unaffected (fixture releases legitimately report nonzero
admissions in synthetic roots).

## Tests — `test_p160_record_admission_audit.py` (16 tests)

Clean audit + replay; post-release evidence alteration; tier-report
tamper (global); approval substitution/reviewer+timestamp edits;
deleted approval; orphaned approval artifact; deleted/duplicated/
chain-broken log entries; forged report state; missing report entry;
duplicate report records; valid-record-survives-blocked-record;
stale rule-version rejection.

## Boundaries

Read-only by construction (no write path to gate artifacts). Does not
reimplement or alter P159 decisions; P154–P159 behavior preserved.
Audit proves *reconciliation*, not correctness of the underlying
evidence — a VERIFIED record is still only as good as the human
approval and upstream tiering that produced it.
