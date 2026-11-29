# Tier B cross-source validation — research-grade only (2026-11-29)

Scope: the 35,390 Tier B admission rows produced by
`tools/run_exception_admission.py` over the 509,277-candidate universe.

## What Tier B means

Tier B = candidate rows that fail only inventory-scope checks (session /
lifecycle / release-gate) but sit on a **cross-source exact-agreement
key**: Chukul and ShareSansar both report identical OHLC for the same
(symbol, date). The agreement join covered 155,577 overlapping pairs —
**154,630 exact four-field matches (99.4%)**; the 947 mismatches were
quarantined via the exceptions feed and later arbitrated by
`tools/conflict_official_resolution.py` (official today-price + floorsheet
evidence).

## Integrity guarantees

- `test_tier_b_official_resolution.py` asserts every Tier B row sits on an
  exact-agreement key and none come from the exception ledger.
- ATO classifications are annotated only on exception-ledger candidates
  (commit `f9b8de4`) so archive rows are not misattributed.
- `admitted_records = 0`; Tier B is research grade, never production.

## Caveats

- Chukul and ShareSansar are independent commercial archives but may share
  NEPSE upstream errors; agreement is corroboration, not exchange truth.
- Tier B rows still require the independent release gate before any
  production use; controlled-research evaluation is post-N R6 (human).
- Conflict keys resolved by floorsheet extremes remain Tier D pending
  upstream correction; volume tie-break showed volumes cannot break OHLC
  ties (both archives match floorsheet qty on 421/425 ties).

## Evidence

- `evidence/admission_tier_assignments_*_2026-11-29.csv` (per-record tier + reasons)
- `evidence/exception_admission_tiers_2026-11-29.json` (aggregate report)
- `evidence/cross_source_agreement_2026-11-29.csv`,
  `evidence/conflict_official_resolution_2026-11-29.csv`
- `docs/P1_P10_STATUS_AND_NEXT_PHASE_2026-11-29.md` (P6 detail)
