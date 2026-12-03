# P322 — Broker Intelligence Hardening + Full Historical Coverage

**Status:** research-only · `admitted_records=0` · `production_activation=false`
**Base:** PR #41 head `1c8b76d1` (P321 preserved byte-identically)
**Methodology version:** `p322-v3`
**Tool:** `tools/p322_broker_intelligence_hardening.py` (`run` / `validate`)
**Tests:** `test_p322_broker_intelligence_hardening.py` (23 tests)

## What changed vs P321

P321 computed broker aggregates over the kaggle floorsheet tape for
2015–2016 only, with a tautological buy==sell check, first-row-wins
duplicate handling, a single eligibility tier, calendar-naive windows
and hardcoded archive paths. P322 re-implements the pipeline with
hardened semantics over **all available 2015-onward floorsheet
datasets**.

## T01 — Independent reconciliation (defect B01 fixed)

P321's "reconciliation" summed buy and sell sides inside the same
accumulation loop — tautological. P322 uses three totals per date:

1. **broker-path total** — sum of per-broker buy turnover accumulated
   through per-(date,broker) buckets (each transaction contributes its
   amount once, via its buyer);
2. **raw-total path** — per-date qty/amount/txn accumulated in
   `process_file_rows` without any broker or symbol split;
3. **independent gross pass** — every selected file re-read in a
   second pass through a *different code path* (`csv.reader` column
   indexing for kaggle/hf, `json.load` for chukul) summing float
   qty/amount/txn over **all** rows with no eligibility logic, then
   compared to pass-A gross floats at 1e-6 relative tolerance. This
   proves no rows were dropped, duplicated or mis-parsed; eligibility
   consistency is enforced by the shared classifier (documented, not
   claimed as independent).

The recon-v2 cross-check compares pass-A **gross** totals (all
contracts, matching recon-v2's basis) against p213 per-symbol
volume/turnover (`recon_v2_status`: `MATCH_SAME_LINEAGE` /
`DIFF_SAME_LINEAGE` / `NO_RECON`) — same-lineage consistency only.
Excluded quantity and turnover are reported **separately per
exclusion class** (`DUPLICATE_IDENTICAL_REST`,
`QUARANTINED_DUP_CONFLICT`, `INELIGIBLE`) in the manifest and the
reconciliation CSV (`excluded_qty_total` / `excluded_amt_total`).

## T02 — Duplicate-contract safety (defect B02 fixed)

Every multi-row `transact_no` group within a file is classified by
full-field signature comparison:

- `IDENTICAL_DUPLICATE` → first row kept, rest excluded and counted
  (`DUPLICATE_IDENTICAL_REST`);
- `CONFLICTING_DUPLICATE` → **all rows quarantined**
  (`QUARANTINED_DUP_CONFLICT`); no first-row-wins anywhere.

`evidence/p322_duplicate_contract_evidence_*.csv` carries group size,
classification, symbols, qty/amount and per-field diffs — the
deduplication evidence package for Agent 6 / Agent 1 (173 identical
contract groups reproduced from P270's register plus any conflicting
groups found in the extended history).

## T03 — Rounding-policy restrictions (defect B03 fixed)

Two eligibility tiers are now distinct:

- `research_eligible` — passes all fatal checks; includes
  `AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY` rows;
- `verified_eligible` — research-eligible AND `AMOUNT_EXACT` only.

Rounding-pending rows contribute to research-tier aggregates but are
**excluded from every `verified_*` column**. Exact source amounts are
preserved; `evidence/p322_rounding_pending_evidence_*.csv` lists every
such row with `expected_qty_x_rate`, `amount_diff` and tier
`RESEARCH_ONLY_NOT_VERIFIED`.

## T04 — Transaction validation (defect B04 fixed)

`classify_row` now requires: non-empty symbol; numeric buyer/seller
codes; positive **integral** quantity; finite positive rate and
amount; non-empty **numeric** transaction id; row date == file date;
calendar status `verified_open` for the file date. Malformed
identifiers (`TXN_ID_SYNTAX`, `BUYER_CODE_SYNTAX`,
`SELLER_CODE_SYNTAX`) are rejected, not merely flagged.

**v3 parser fix:** the first full-history run exposed that kaggle
serializes broker codes and transaction ids as floats on ~72 dates
(`95.0`, `2023121305003468.0`), silently zeroing those dates'
eligibility. `_norm_code` strips the decimal tail only for
numerically-integral values at the file-parse layer; genuinely
non-numeric codes (e.g. `D01`) are preserved and remain ineligible.

## T05 — Participation mathematics (defect B05 fixed)

Per broker per date three percentages are emitted:

- `participation_buy_pct` = buy_turnover / market txn turnover
- `participation_sell_pct` = sell_turnover / market txn turnover
- `participation_combined_pct` = (buy+sell) / (2 × market txn turnover)

where market txn turnover = Σ transaction amounts (each transaction
counted once). Per-date identity `broker_buy == raw == market` is
enforced in the reconciliation CSV (`broker_sum_buy_turnover` vs
`market_raw_buy_turnover`); the fixture test proves each methodology
sums to 100% (±0.01).

## T06 — Historical window integrity (defect B06 fixed)

Windows are anchored at the last session date and evaluated against
**canonical `verified_open` calendar sessions**, not just dates with
data:

- `sessions_expected` / `sessions_missing` /
  `missing_source_dates` (verified-open sessions with no floorsheet
  file at all) / `broker_inactive_dates` (sessions with data where
  the broker did not trade) are emitted per window;
- `completeness` ∈ `COMPLETE`, `PARTIAL_BROKER_INACTIVE`,
  `MISSING_SOURCE_SESSIONS`, `NO_SOURCE_DATA`, `NO_DATA`;
- accumulation/distribution streaks must be **consecutive sessions
  ending at the anchor**: a missing-source session truncates the
  streak (`streak_truncation=TRUNCATED_AT_MISSING_SESSION:<date>` or
  `NO_DATA_AT_ANCHOR:<date>`) instead of being silently skipped; a
  session with data but no broker activity legitimately breaks it.

## T07 — Stock-level broker intelligence (defect B07 fixed)

`p322_broker_symbol_daily_YYYY_*.csv.gz` (per year, gzipped):
broker × symbol × trading-date aggregates with buy/sell qty and
turnover, txn counts, net qty/turnover, and parallel `verified_*`
columns. `p322_broker_symbol_window_analytics_*.csv.gz` carries the
1D/1W/1M/3M/6M/1Y/2Y lookback per broker×symbol (net turnover,
turnover, active days) anchored at the last session — the granularity
the NEPSE stock scanner needs.

## T08 — Broker directory

No new NEPSE/SEBON member-directory evidence exists in staged
archives (re-checked: no member/broker-list files under
`data/staging/`). All codes remain `UNVERIFIED_CODE_ONLY`; P199/P249
HOLD stands. No identity inference performed.

## T09 — Historical coverage extension

Coverage priority (first source wins a date; overlaps recorded, not
merged):

| Source | Coverage | Role |
|---|---|---|
| `kaggle_floorsheet` | 2015-01 → 2026-04-29 (2,538 files) | primary contract tape |
| `hf_floorsheet` | 2024-01 → 2026-08-26 (603 .csv.gz) | secondary; selected only for dates kaggle lacks (~2026-04-30 → 2026-08) |
| `chukul_floorsheet` | 2023-01 → 2026-11-27 (891 JSON) | tertiary; selected only for dates lacking both above (~2026-08 → 2026-11) |

Multi-source overlap dates are recorded in
`p322_source_availability_*.json` / `p322_date_availability_*.csv`
(`all_sources_with_file`). All three sources are NEPSE-lineage family
captures — cross-source agreement is a **consistency** check, not
independence. No competing reconstruction pipeline was created;
Agent 7's chronology interfaces untouched.

## T10 — Sector integration

No effective-dated symbol→sector master exists in this repo (checked
`verified/sector/*` — index-level only; srijan `symbols.json` — names
only; upstream scanner `nepse_sector_membership_candidates` —
present-day `candidate_unverified`, explicitly not valid for
historical intervals). Present-day classifications are **not**
applied retrospectively.

The hf floorsheet carries a **source-declared** `sector` column per
transaction; it is used only for hf-lineage dates and emitted as
`p322_sector_broker_monthly_*.csv` flagged
`SOURCE_DECLARED_SECTOR_POINT_IN_TIME`. Sector rotation for the
kaggle-era majority of history remains `NOT_SUPPORTED` pending an
effective-dated membership master (Agents 3/4 coordination point).

## T11 — Reproducible execution + memory-bounded design (B09/B10 fixed)

- `--archive-root` CLI arg or `NEPSE_ARCHIVE_ROOT` env var; no
  machine-specific paths in logic (the P321 constant is only a
  default).
- Every selected input file is SHA-256 hashed **before** parsing;
  hashes are bound into `p322_broker_export_manifest_*.json`.
- `--verify-manifest` re-hashes all manifest inputs and refuses to
  compute on drift.
- `methodology_version` is embedded in the manifest; `validate`
  re-hashes every committed output and fails on drift — deterministic
  regeneration is `run` → identical outputs → `validate` OK.
- **Memory architecture (v2):** per-file broker×symbol buckets are
  flushed immediately to per-year gzip outputs; global state holds
  only compact per-broker and per-(broker,symbol) float64 series
  (window analytics) plus per-date Decimal totals — never the full
  broker×symbol×date table. Window analytics are research-tier
  float64; exact Decimal values live in the daily artifacts.

## T12 — Testing

22 regression tests covering: eligibility edge cases (integral qty,
rate/amount/txn-id syntax, session status, row-date mismatch),
duplicate identical/conflicting classification, accumulator tier
layout, process-level exclusion accounting, broker/symbol series
accumulation, end-to-end run on a synthetic archive
(reconciliation, participation sums = 100%, manifest invariants),
`validate()` pass, and missing-session streak truncation.

## Outputs (all `evidence/p322_*_2026-12-01.*`)

| Artifact | Content |
|---|---|
| `p322_reconciliation_daily` | per-date 3-way totals + recon-v2 cross-check + excluded classes |
| `p322_broker_daily_aggregates` | broker×date buy/sell/net/txn, 3 participation pcts, verified tier |
| `p322_broker_window_analytics` | 7 windows × net/participation/completeness + streaks |
| `p322_broker_symbol_daily_YYYY` | broker×symbol×date, research+verified (gz, per year) |
| `p322_broker_symbol_window_analytics` | broker×symbol anchor lookbacks (gz) |
| `p322_sector_broker_monthly` | hf-lineage source-declared sector rotation |
| `p322_duplicate_contract_evidence` | dup groups classified + field diffs |
| `p322_rounding_pending_evidence` | every pending-policy row, exact amounts |
| `p322_transaction_flagged_exceptions` | all notable-flag rows |
| `p322_date_availability` | per-calendar-date source coverage |
| `p322_source_availability` | per-source file counts/ranges/overlaps |
| `p322_broker_export_manifest` | input+output hashes, methodology, restrictions |

## Final run statistics (p322-v3)

| Metric | Value |
|---|---|
| txn rows seen | 98,586,660 |
| research / verified eligible | 98,446,179 / 98,445,659 |
| excluded rows | 140,481 |
| dates with selected floorsheet | 2,676 (2015-01-01 → 2026-11-27) |
| dates reconciled / mismatches | 2,671 / 0 |
| independent gross parse failures | 0 |
| broker codes | 93 (`UNVERIFIED_CODE_ONLY`) |
| broker×symbol pairs | 47,156 |
| duplicate groups | 8,045 (2,421 identical / 5,624 conflicting-quarantined) |
| rounding-pending rows | 520 (research tier only) |
| recon-v2 same-lineage | 1,775 MATCH / 851 DIFF / 45 NO_RECON |

Four selected dates yield zero research rows, all explained:
2020-05-12/13 are `verified_exceptional_open` (correctly
session-ineligible); 2023-02-16 (kaggle) and 2024-12-19 (hf) carry
degenerate all-identical transaction ids → entire files quarantined
as `CONFLICTING_DUPLICATE`. The v2→v3 `.0`-code fix recovered
~5.87M rows that v2 had silently excluded.

`p322_broker_symbol_daily_YYYY_*.csv.gz` (12 per-year files,
~340 MB total) and `p322_transaction_flagged_exceptions_*.csv`
(35 MB) are regenerable from the pinned input hashes in the
manifest and are kept out of git (P321 precedent).

## Remaining hard blockers

- Broker identity: NEPSE/SEBON effective-dated member directory
  (T08/T04-identity) — external.
- Rounding policy + dedup policy: authoritative NEPSE rule needed to
  promote research→verified tiers (T03/T02 resolution).
- Effective-dated symbol→sector master for historical rotation (T10).
- kaggle tape ends 2026-04-29; hf/chukul extend to 2026-11-27 but are
  unvalidated single captures — flagged, not admitted.
- Independent human review / release-gate sign-off — never
  self-approved.
