# P135 — P131 lifecycle first-trade sweep v3: separated coverage + official session reconciliation

> **Superseded 2026-11-30 (commit `8cb8a3a`)**: official-control reconciliation
> was tightened to exact integer equality + 0.01 NPR turnover bound,
> `calendar_conflict` dates now count as unresolved denominator members, and
> valid-contract coverage requires zero bad-header files. The candidate set
> shrank from 3 to **1 (SYPNL 2025-12-10)**; RSML/SABBL moved to review
> tiers. See regenerated `summary.json` and `methodology.md` for current
> semantics — the gate descriptions below remain accurate but the tier
> counts and candidate table are historical.

Date: 2026-11-30 · Repo: `Nepse-master-data` · Tool: `tools/p131_lifecycle_first_trade_sweep.py`
Evidence: `evidence/p131_lifecycle_first_trade_sweep_2026-11-30/` (regenerated)
`admitted_records=0` — review-only; no admission.

## What changed vs the P131 v2 sweep

The earlier sweep measured coverage as a single "every verified-open session
has a floorsheet file" boolean from an implicit start. v3 separates the
measurements and tightens every gate:

- **Applicable lifecycle start is explicit** —
  `max(classification_trading_start_date, lifecycle_valid_from)`; when absent
  the row is `LIFECYCLE_START_UNKNOWN_REVIEW`. Archive start is never used as
  proof of lifecycle commencement.
- **Coverage denominator includes unresolved dates** — verified-open sessions
  *plus* non-verified-open calendar rows that are not verified-closed
  (`project_accepted_open`, conflicts) and floorsheet file dates absent from
  the calendar. Unresolved dates can never silently disappear.
- **Separated coverage measurements** per symbol over
  `[lifecycle_start, candidate]`:
  - `floorsheet_file_availability` / `_pct`
  - `valid_contract_coverage` / `_pct` (header-only/truncated files do not count)
  - `official_reconciled_sessions` — floorsheet session aggregates
    (contract count, share volume, turnover, traded securities) reconciled
    against official NEPSE controls (`official_market_summary_raw` +
    `market_summary_daily`) within 0.5% per control; `RECONCILED_MATCH`
    requires all four controls
  - `historical_lifecycle_coverage_complete` — true only with zero unresolved
    denominator dates and full file + valid-contract coverage
- **Earlier independent observations are bucketed** — verified-open earlier
  dates veto (`EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW`); observations on
  unresolved/closed/unknown dates are contradictions
  (`EARLIER_OBSERVATION_UNRESOLVED_SESSION_REVIEW`), never ignored.
- **Official session reconciliation gate** — a first-execution proposal
  additionally requires the candidate session itself to be `RECONCILED_MATCH`;
  otherwise `OFFICIAL_SESSION_RECONCILIATION_{MISMATCH,PARTIAL,UNAVAILABLE}_REVIEW`.
- **New fields kept distinct, never substituted**:
  `official_listing_date` (lifecycle event register),
  `exchange_reported_trading_start_date` (classification),
  `earliest_observed_positive_volume_date`,
  `proposed_first_executed_trade_date`,
  `independently_established_first_executed_trade_date` (always empty).
- **Identity/lifecycle input validation** — duplicate calendar dates with
  conflicting statuses → `calendar_conflict` (never verified open);
  security_id/ISIN duplicates and inverted lifecycle intervals land in
  `input_validation_issues` and block proposals.
- **`lifecycle_review_queue.csv`** — every unresolved equity with explicit
  `review_reasons`.

## Regenerated results (2,678 floorsheet files, 281 equities)

| Tier | Count |
|---|---|
| OFFICIAL_SESSION_RECONCILIATION_UNAVAILABLE_REVIEW | 94 |
| FLOORSHEET_CONTRACT_VALIDATION_FAIL | 56 |
| EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW | 41 |
| PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE | 36 |
| LIFECYCLE_IDENTITY_BOUNDARY_REVIEW | 18 |
| HISTORICAL_COVERAGE_INCOMPLETE_REVIEW | 14 |
| NO_FLOORSHEET_POSITIVE_VOLUME | 12 |
| OFFICIAL_SESSION_RECONCILIATION_MISMATCH_REVIEW | 7 |
| **MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE** | **3** |

Official session reconciliation across all candidate sessions:
`RECONCILED_MATCH` 3 · `RECONCILED_MISMATCH` 8 · `NO_OFFICIAL_CONTROL` 258 —
the official NEPSE control capture only covers the recent window, so most
historical candidates correctly land in UNAVAILABLE rather than being
silently passed.

### Remaining first-trade candidates

| Symbol | Proposed | Lineages | Lifecycle state |
|---|---|---|---|
| RSML | 2026-02-16 | chukul + sharehub + sharesansar-lineage | `valid_from`/`trading_start` already 2026-02-16, `verified_secondary_first_trade_archive_match`, `first_executed_trade_date` empty |
| SABBL | 2026-02-16 | chukul + sharehub + sharesansar-lineage | same — all three fields already aligned |
| SYPNL | 2025-12-10 | chukul + sharehub + sharesansar-lineage | same |

All three are recent listings (security_ids 9303–9306) whose classification
`tradingStartDate` equals the first observed executed trade — internally
consistent. They remain **candidates**, not established first trades;
populating `first_executed_trade_date` is an upstream lifecycle-register
decision.

## Verification

- `python3 -m unittest test_p131_lifecycle_first_trade_sweep` — 21 tests OK
  (updated for the new `credible_earlier_observations` bucket shape and
  `coverage_measurements`/`session_denominator` API; added unresolved-date
  denominator coverage).
- Full suite: `python3 -m unittest discover` — 221 tests OK.
- Sweep rerun is deterministic; regenerated CSVs/JSON match the committed
  evidence byte-for-byte.

## Still blocked (unchanged)

- Authenticated NEPSE daywise summaries / original contract rows for the
  historical turnover conflicts (P133) — not present in any local lineage.
- Deeper official-control coverage for pre-capture-window sessions —
  requires NEPSE historical backfill (external).
- Human release-gate approval and upstream lifecycle-register application
  of the 3 candidates — human/upstream decisions.
