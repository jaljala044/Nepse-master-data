# P269 — Raw archive verification and missing-date search (issue #16)

Stamp: `2026-12-01` · Branch: `p269/raw-archive-verification` · Base: `p268/date-activity-crosscheck-2015-2016` (`ee79aa3`)

Research-only. `admitted_records=0`, `production_activation=false`. Staged raw files were read in place; nothing was uploaded, modified, interpolated, or admitted.

## Scope

Tracking issue #16 asks for two works over the 13 P267 dates:

- **Work A** — the six P267 `PARTIAL` Kaggle floorsheets: re-hash bytes, verify schema/columns, row counts, embedded dates, numeric fields, `qty*rate≈amount` arithmetic, contract-ID duplicates and file-order `#` monotonicity, broker-code syntax, symbol coverage, and reconcile per-symbol aggregates to the P213 v2 derived OHLCV.
- **Work B** — the seven P267 `NOT_FOUND` dates: search the mounted archive, the `NEPSE Historical Floorsheet.zip` central directory, other local mirror roots, and ZIP snapshots for filename or content matches under alternate date formats.

## Evidence artifacts

- `evidence/p269_raw_archive_verification_2026-12-01.json` — full machine-readable report.
- `evidence/p269_candidate_ledger_2026-12-01.csv` — 13-row candidate ledger.
- `evidence/p269_sha256_verification_2026-12-01.csv` — SHA-256/byte verification for the six Work-A files.
- `tools/p269_raw_archive_verification.py` — reproducible verifier/searcher (`run` / `validate`).
- `test_p269_raw_archive_verification.py` — regression tests for historical evidence and scanner behavior.

## Work A — six PARTIAL files

All six files exist under the mounted Kaggle archive
`data/staging/kaggle_floorsheet/NEPSE_data/2015/` and match the P267 manifest,
the P131 floorsheet hash manifest, and the historical floorsheet manifest on
SHA-256 and row count; byte counts match P267 and the historical manifest only (P131 has no byte-count field). Header is the expected Kaggle schema
(`#, Transact. No., Symbol, Buyer, Seller, Quantity, Rate, Amount, Date`).

| Date | Rows | SHA-256 | Arithmetic | Contract-ID dup | Broker syntax | P213 reconcile | P269 disposition |
|---|---:|---|---|---|---|---|---|
| 2015-02-18 | 2,348 | match | pass | 0 | pass | match (0 mismatches) | RECOVERED |
| 2015-02-26 | 1,480 | match | pass | 0 | **1 fail** | match (0 mismatches) | PARTIAL |
| 2015-05-25 | 677 | match | pass | 0 | pass | match | RECOVERED |
| 2015-07-26 | 769 | match | pass | 0 | pass | match | RECOVERED |
| 2015-12-06 | 2,790 | match | pass | 0 | pass | match | RECOVERED |
| 2015-12-27 | 3,628 | match | pass | 0 | pass | match | RECOVERED |

Notes:

- `RECOVERED` is applied only within the supported scope: raw-byte integrity +
  schema + arithmetic + same-source P213 reconciliation. It is **not** exchange
  certification or session-completeness proof, and P213 agreement is
  floorsheet-derived same-source reconciliation — **not independent
  corroboration** of the original floorsheet.
- 2015-02-26 stays `PARTIAL` because one row fails broker-code syntax: LBL
  contract `201502262500358` (file row 1206) has an empty `Seller`. That exact
  row is already ledgered as `BROKER_CODE_SYNTAX_FAIL` in the P131 contract
  exception ledger and as a `CONTRACT_ROW_EXCEPTION`/`QUARANTINED_EXCEPTION` in
  P266. The raw bytes are verified; the known row exception is preserved, not
  repaired.
- Only `#` was checked for file-order monotonicity; contract-ID monotonicity was not checked, and contract
  identifiers were **not** used to infer execution sequence (per assignment).
- No amount-arithmetic mismatches, malformed numerics, duplicate contract IDs,
  embedded-date mismatches, or short rows were found in any of the six files.

## Work B — seven NOT_FOUND dates

All seven dates are `VERIFIED_OPEN` trading sessions in the committed calendar
(`evidence/session_calendar_extension_2026-11-29.csv`, Chukul
`281`-symbol corroboration in `evidence/pr469_baseline/nepse_session_calendar.csv`).
They are therefore **not** classifiable as confirmed no-trade days.

Search scope: filename search across the Elite `data/staging/` tree, the master
`data/staging/nepse_floorsheet_monthly`, the master repo root, and 17 listed ZIP
central directories; content scan of the Kaggle `NEPSE_data` tree; alternate
date tokens (`YYYY_MM_DD`, `YYYY-MM-DD`, `YYYYMMDD`, `DD-MM-YYYY`, `DD/MM/YYYY`,
`MM-DD-YYYY`, `YYYY.MM.DD`, etc.).

Result per date (identical pattern for all seven):

| Date | Calendar | Floorsheet transaction rows | Header-only floorsheet placeholders | OHLCV/index candidates | P269 disposition |
|---|---|---:|---:|---:|---|
| 2015-06-01 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-02-21 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-04-05 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-08-08 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-08-09 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-08-10 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |
| 2016-11-30 | VERIFIED_OPEN | 0 | 1 | 2 | CANDIDATE_FOUND_REVIEW |

Candidate detail:

- **1 header-only floorsheet placeholder per date** —
  `data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet/<year>/<date>.csv`
  (61 bytes, schema `date,transaction_no,symbol,buyer,seller,quantity,rate,amount`,
  zero data rows). These are floorsheet-format files with no transaction rows on
  verified-open, volume-positive sessions; they are treated as anomalous
  placeholders/failed captures requiring review, **not** as no-trade evidence.
- **2 OHLCV/index candidates per date** — `srijan_nepse_data/daily/<year>/<date>.csv`
  (per-symbol OHLCV, e.g. 92–146 rows) and `hf_indices/<date>.csv.gz` (sector
  index rows). These are not floorsheet contract evidence and were not used to
  infer floorsheets.
- **0 ZIP central-directory hits** across the 17 ZIP paths listed in the historical JSON, including
  `NEPSE Historical Floorsheet.zip` (2,678 entries).
- **0 floorsheet transaction rows** recovered for any of the seven dates.

`CANDIDATE_FOUND_REVIEW` means candidates exist but none contain floorsheet
transaction rows; the dates remain floorsheet-unrecovered. They must not be
classified as confirmed closed sessions with missing files, nor as no-trade.

## Distinctions required by the assignment

- **Raw-byte integrity** — established for the six Work-A files via SHA-256/byte
  hash and row-count comparisons against three manifests, and byte counts against two. These are not proof of independent source lineage.
- **Arithmetic validity** — `quantity*rate ≈ amount` held for every parsed row;
  no malformed numerics.
- **Same-source reconciliation** — per-symbol aggregates match P213 v2 exactly;
  this is internal consistency, not independent corroboration.
- **Independent source corroboration** — **not established** for any of the 13
  dates. The header-only rajeevpaudel placeholders and OHLCV/index files do not
  corroborate floorsheet transaction content.

## Limitations

- Matching historical hashes establish byte integrity only — not exchange
  certification or session completeness.
- Missing files are not confirmed closed trading sessions; all seven are
  verified-open with corroborated volume.
- SAPDBL/SKDBL identity conflict remains unresolved (preserved).
- No interpolation, synthetic rows, paid APIs, or canonical admission.

## Next steps

- Continue unresolved P266 gap IDs not owned by concurrent agents
  (`CONTRACT_ROW_EXCEPTION`, `OHLCV_RECONCILIATION_CONFLICT`, etc.) after this PR.
- The seven floorsheet gaps remain open pending an independent transaction-level
  source; the rajeevpaudel header-only placeholders are queued for review as
  possible failed captures rather than evidence.

## Versioned rerun (2026-12-17)

The historical report records desktop roots and 17 ZIP paths; it does not cover the external drive. The corrected scanner requires a new `--output-dir` and rejects missing requested roots and invalid ZIPs. Candidate counts are date-bound and not unique-contract certification. A physical rerun against the actual archive remains required.
