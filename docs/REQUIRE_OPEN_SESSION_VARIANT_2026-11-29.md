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
