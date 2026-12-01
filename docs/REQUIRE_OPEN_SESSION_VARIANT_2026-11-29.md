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

## Post-gate impact — corrected by shadow admission run

The parallel stream ran `run_exception_admission.py` over the filtered
feeds (`data/staging/nsfilter_run/`):

| tier | canonical | nsfilter | delta |
|---|---:|---:|---:|
| reviewed | 526,348 | 446,528 | −79,820 |
| A | 213,051 | 213,051 | 0 |
| B | 35,400 | 35,400 | 0 |
| C | 124,290 | 123,393 | −897 |
| D | 153,607 | 74,684 | −78,923 |

**Correction to an earlier pair-level estimate:** I initially projected
~24.7k verified rows would lose `repeats_quarantine_match` because
their repeat-pair neighbors are phantom non-session rows. The shadow
run disproves this — those keys remain D because the flag comes from
the pinned repeats *inventory artifact* (external, unchanged by the
feed filter), not from recomputed pairs. Verified against shadow tier
assignments: repeats-only keys stay `D_QUARANTINED`.

Actual nsfilter effect: removes 78,923 phantom D rows + 897 phantom C
rows from the review pool — strictly cleaner pool, zero eligible-tier
change, but **no promotion of existing verified rows**. Clearing the
24,722 inventory-flagged verified rows requires repeat-inventory
re-adjudication, a separate task.
