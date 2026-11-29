# require_open_session feed variant — quantification — 2026-11-29

Ran `tools/build_security_master.py --require-open-session` into
`evidence_nsfilter/` (gitignored, ~171MB, regenerable) to measure the
ingest-side non-session filter before any canonical adoption.

## Result

| feed | canonical rows | filtered rows | dropped |
|---|---:|---:|---:|
| sharesansar_history | 235,007 | 155,577 | **79,430** |
| chukul_history | 272,941 | 272,551 | **390** |
| exception_ledger | 1,329 | 1,329 | 0 |

Candidate rows: 429,457. `require_open_session: true` recorded in the
variant manifest; sessions feed sha unchanged (calendar pin `855013e7`).

## Cross-check vs phantom audit

- ShareSansar drop (79,430) **exactly matches**
  `evidence/non_session_candidate_audit_2026-11-29.json` (79,430 phantom
  rows: 55,338 absent-from-calendar + 24,092 VERIFIED_CLOSED).
- Chukul drop (390) ≈ adjudicated phantom set (387 rows on 5 dates) +
  3 additional non-VERIFIED_OPEN rows.

## Assessment

The filter removes only rows already classified non-session/Tier D
downstream — zero admission impact expected, but it shrinks the
candidate surface upstream of adjudication and prevents phantom bars
from ever reaching consumers. Recommend adopting `--require-open-session`
on the next canonical feed regeneration (pipeline-owner decision;
canonical `evidence/` untouched by this variant run).

## Post-variant verification (row-level)

Diffed canonical vs filtered source extracts key-by-key:

- chukul: 390 dropped = exactly the 5 adjudicated phantom dates
  (2015-02-19:59, 2015-12-04:54, 2015-12-25:53, 2019-03-09:87,
  2021-03-08:137). **0 rows dropped on VERIFIED_OPEN days.**
- sharesansar: 79,430 dropped = 55,338 NOT_IN_CAL + 24,092
  VERIFIED_CLOSED — matches `non_session_candidate_audit` exactly.
  **0 rows dropped on open days.**

The filter is provably lossless for session data; adoption on the next
canonical regeneration is safe.

## Post-gate impact correction — repeats quarantine collapse

Earlier assessment ("zero admission impact") covered Tier-A composition
only. Post-gate blocker analysis shows a much larger effect:

- 24,724 Tier-D rows are quarantined **solely** on
  `repeats_quarantine_match` (session + lifecycle otherwise clean).
- Of their repeat-pair neighbors, **46,526/46,528 endpoint touches are
  non-session dates** (VERIFIED_CLOSED 16,228 / NOT_IN_CALENDAR
  30,298) — ShareSansar carried-forward phantom bars duplicating the
  prior session's OHLCV.
- **24,722/24,724 keys have ONLY non-session repeat neighbors** — under
  `require_open_session` those phantom rows never enter the candidate
  set, the repeat pairs vanish, and the sole D-blocker disappears.

Net: nsfilter adoption would not change Tier A but is projected to make
~24.7k verified rows promotable (B/C) on the next admission cycle —
which now requires a new release-gate approval regardless (tier sha
changes). This upgrades nsfilter from cosmetic to the single highest-
leverage pending data fix.
