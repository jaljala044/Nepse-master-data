# P96–P100 execution report — 2026-11-29

## P96 — Actual consolidated quarantine key reconciliation

Executed the dry-run reconciliation and preserved `evidence/quarantine_dry_run_result_2026-11-28.json`.

- Exception ledger rows: 1,329; unique symbol/date keys: 1,329.
- Consolidated comparison rows: 1,329; unique symbol/date keys: 1,329.
- Inverted-range ledger rows: 22; unique symbol/date keys: 22.
- Unmatched comparisons: 0; extra comparisons: 0; unknown inverted keys: 0.
- Held rows: 1,329; admitted rows: 0.

This is a dry-run inventory reconciliation only. It does not promote corrections, mutate raw sources, or certify exchange session truth.

## P97 — AHPC ShareHub-derived LTP/volume field evidence

Preserved `evidence/ahpc_sharehub_archive_field_evidence_2026-11-28.csv` with two dated AHPC records:

- 2010-07-27: archive LTP/volume 479/672 versus original close/volume 465/876.
- 2011-01-03: archive LTP/volume 454/990 versus original close/volume 440/162.

These rows remain `HOLD_FIELD_EVIDENCE_ONLY`. LTP and volume corroboration does not rewrite OHLC, establish session scope, or admit the exception rows.

## P98 — First 12-month historical LTP comparison

Created `evidence/sharehub_ltp_exception_comparison_batch01.csv`.

- Rows: 73; symbol: AHPC only.
- Date range: 2009-11-25 through 2010-11-30.
- Archive LTP matched original close: 72 rows.
- Archive LTP differed from original close: 1 row (2010-07-27), retained as field evidence only.
- Duplicate symbol/date keys: 0; exact duplicate rows: 0.

## P99 — Second 12-month historical LTP comparison

Created `evidence/sharehub_ltp_exception_comparison_batch02.csv`.

- Rows: 92; symbol: AHPC only.
- Date range: 2010-12-06 through 2011-11-27.
- Archive LTP matched original close: 91 rows.
- Archive LTP differed from original close: 1 row (2011-01-03), retained as field evidence only.
- Duplicate symbol/date keys: 0; exact duplicate rows: 0.

## P100 — Third 12-month historical LTP comparison

Created `evidence/sharehub_ltp_exception_comparison_batch03.csv` for the next chronological AHPC exception window, 2011-12-08 through 2012-11-28.

- Target exception keys in window: 75.
- Monthly LTP archive comparisons written: 74.
- Archive LTP matched original close: 74/74.
- Duplicate symbol/date keys: 0; exact duplicate rows: 0; overlap with batch01/batch02: 0.
- Missing archive key: AHPC 2012-01-19. The `Shubhamnpk/yonepse` monthly LTP file `data/ltp/monthly/2012-01.json` blob `fa7bad84babdad164fc028d0932571c909f84c4a` does not list 2012-01-19 in `dates`.

The missing key was preserved separately in `evidence/sharehub_ltp_missing_key_recovery_batch03.csv`. Dated alternate evidence from `srijankarki07/nepse-data` `data/daily/2012/2012-01-19.csv` blob `4b8f0a6246e51c7dc2aa922a92cadabfc411385a` reports AHPC close 301 and volume 112, matching the original close 301.0. This is corroborating field evidence only; it does not prove LTP semantics, session scope, or OHLC correction.

## Duplicate-entry check

Checked the committed evidence inventories for this workstream:

- `ohlcv_exception_recovery_ledger_2026-11-28.csv`: 1,329 rows, 1,329 unique symbol/date keys, 0 duplicate keys, 0 exact duplicate rows.
- `consolidated_ohlcv_exception_comparison_2026-11-28.csv`: 1,329 rows, 1,329 unique symbol/date keys, 0 duplicate keys, 0 exact duplicate rows.
- `inverted_high_low_recovery_ledger_2026-11-28.csv`: 22 rows, 22 unique symbol/date keys, 0 duplicate keys.
- `sharehub_ltp_exception_comparison_batch01.csv`: 73 rows, 73 unique keys.
- `sharehub_ltp_exception_comparison_batch02.csv`: 92 rows, 92 unique keys.
- `sharehub_ltp_exception_comparison_batch03.csv`: 74 rows, 74 unique keys.
- `sharehub_ltp_missing_key_recovery_batch03.csv`: 1 row, 1 unique key.
- `recent_exception_ltp_comparison_2026-11-28.csv`: 11 rows, 11 unique keys.

Batch03 plus its missing-key recovery covers all 75 target AHPC keys for 2011-12-01 through 2012-11-30 with no overlap against earlier batches.

Also checked the untracked staging extracts under `data/staging/`:

- `listed_companies.csv`: 652 rows; `id` and `symbol` are unique; no exact duplicate rows. Repeated `companyName` values are expected because one issuer can have equity, preference, debenture, or fund instruments; they are not duplicate instrument rows.
- `security_directory.csv`: 571 rows; `id` and `symbol` are unique; no exact duplicate rows.
- `api_json_2026-11-21/companies.json`: 365 entries; 365 unique symbols; no duplicates.
- The repeated `securityName` value "Everest Bank Limited" maps to distinct symbols `EBL` and `EBLD86`; this is not a duplicate instrument entry.

## Coverage and safety

After batch03, AHPC LTP evidence covers 240 of 588 exception-ledger keys. Remaining AHPC exception keys: 348, beginning with 2012-12-02. No raw source files changed, no corrections admitted, no scanner eligibility changed, and every evidence row remains HOLD.
