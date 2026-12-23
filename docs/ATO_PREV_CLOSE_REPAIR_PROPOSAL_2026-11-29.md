# ATO prev-close repair proposal — exception ledger open field (2026-11-29)

Status: proposal only. No ledger row has been or will be modified by this
repo; repair requires upstream change control and human review.

## Finding

1,284/1,329 exception-ledger keys have `open_equals_previous_close=true`
and 1,325 have `open_outside_range=true`. The 11 keys covered by the
pinned official NEPSE `today-price` capture all resolve identically
(`tools/nepse_official_field_resolution.py`):

- ledger `open` == official `previousDayClosePrice` (NOT `openPrice`)
- ledger `high`/`low`/`close` == official `highPrice`/`lowPrice`/`closePrice`
- official `openPrice` (includes the pre-open auction) differs from the
  ledger open on every covered key

This is one systematic misassignment — a carried-forward previous close
stored in the open field — not 1,329 independent defects.

## Proposed field-level repair

For each affected key, upstream should:

1. Set `open` := official `openPrice` for the 11 keys inside the
   today-price capture window (already pinned per-key in
   `evidence/nepse_official_field_resolution_2026-11-29.csv`).
2. For the remaining 1,318 keys (predating the 2025-11-27 capture
   window), obtain official historical OHLC — the same backfill blocked
   under post-N P1 — before repair. Do NOT substitute
   `previous_observed_close`; that would preserve the defect.
3. Preserve the original ledger value in an audit field
   (e.g. `open_as_captured`) rather than overwriting silently.
4. Re-run `tools/run_exception_admission.py` after repair; repaired keys
   re-classify on their merits (most should remain Tier D until the ATO
   semantics gate is defined, since auction opens need auction evidence).

## What this does NOT do

- Does not admit any record (`admitted` stays 0).
- Does not resolve the 947 Chukul↔ShareSansar conflict keys — separate
  quarantine, arbitrated in
  `evidence/conflict_official_resolution_2026-11-29.csv`.
- Does not certify the trading calendar or lifecycle register.
