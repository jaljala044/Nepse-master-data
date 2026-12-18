# Regression qualification — 2026-12-11 (commit e6d6eb62a)

## Result: ZERO genuine regressions. All 22 anomalies are environmental.

`git diff 16caf4e57..e6d6eb62a` is 100% additive (7 new files, +1349 lines);
no pre-existing file was modified, so baseline and new commit run identical
code for every failing test.

## Individual failure/error inventory

### Errors (3)

| test | root cause |
|---|---|
| `test_eligibility_diagnostic.test_report_targets_reject_hard_link_alias` | `os.link` → ENOTSUP: TMPDIR on exFAT |
| `test_eligibility_diagnostic.test_report_targets_reject_hard_linked_report_destinations` | same |
| `test_historical_gap_audit.test_overlay_sha256_pin` | pinned overlay path resolves via `HGA_TURNOVER_WORKTREE`; unset in this nested worktree (CI sets `.hga-producer`) |

### Failures (19) — all in capture-intake publication tests

`test_p147_capture_intake` (2), `test_p148_capture_intake_security` (3),
`test_p149_archive_integrity` (13), `test_p149_capture_intake_defects` (1).
All fail inside `_publish_no_clobber`/index publish: `os.link` returns
`OSError [Errno 45] Operation not supported` because test tempdirs live under
`TMPDIR=/Volumes/Untitled 2/NEPSE/master-development-controller/tools/devin/tmp`
— the `/Volumes/Untitled 2` volume is **exFAT** (no hardlink support).

The hardlink publish is deliberate evidence protection ("No rename fallback:
rename can overwrite an existing destination", `tools/p147_capture_intake.py`).
It was NOT weakened.

## Baseline reproduction (identical conditions)

Worktree `/tmp/npse-baseline-wt` @ `16caf4e57`, default (broken) env:
**identical 19 failures + 3 errors** (118 tests, FAILED failures=19 errors=3).

Same worktree, corrected env (`TMPDIR=/tmp/npse-test-tmp`,
`HGA_TURNOVER_WORKTREE=/Volumes/Untitled 2/NEPSE/md-a3-turnover-wt`):
**118 tests OK** — identical to the new commit under the same env.

## Why the earlier 642-test run passed

`issue109-certification/full_regression_20261211_180339` ran in a worktree
located directly under `/Volumes/Untitled 2/NEPSE/`, so `hga_lib` resolved
`A3_WT=/Volumes/Untitled 2/NEPSE/md-a3-turnover-wt` by location (overlay pin
passes), and its TMPDIR was the default APFS `/var/folders` (hardlinks work).

## Environmental corrections applied

- `AGENTS.md` Verify section now documents both requirements.
- No test was skipped, no assertion weakened, no evidence protection bypassed.

## Full suite under corrected env

`TMPDIR=/tmp/npse-test-tmp HGA_TURNOVER_WORKTREE=/Volumes/Untitled 2/NEPSE/md-a3-turnover-wt python3 -m unittest discover`
on commit e6d6eb62a: **655 tests, OK** (314s). Identical command on baseline
worktree for the affected subset: 118 tests OK — baseline and new commit are
equivalent under identical conditions.
