# P309 — targeted duplicate reconciliation + NMB low-price resolution

Stamp: `2026-12-17` · Branch: `chatgpt/p309-fallback-validation-20261217` (PR #148)
Research-only. `admitted_records=0`, `production_activation=false`.

## Scope

Numerical resolution of the six unresolved rows in
`evidence/p309_exact_key_candidate_disposition_2026-12-17.csv` against actual
local floorsheet archives (`data/staging/nepse_historical_floorsheet`,
byte-identical to `kaggle_floorsheet`). The ten `CANDIDATE_RETAIN_RECON` rows
were not re-analyzed per owner instruction.

## Volume disputes — resolved

`tools/p309_targeted_duplicate_reconciliation.py` run on the three real
floorsheets (SHA-256 pinned in
`evidence/p309_targeted_reconciliation_results_2026-12-17.json`). All four keys
returned `DUPLICATE_DELTA_RECONCILED`: the raw tape contains exact-duplicate
contract rows (identical buyer/seller/quantity/rate/amount signature), and the
deduplicated volume equals the control value.

| date | symbol | raw vol | dup contract(s) | corrected vol |
|---|---|---|---|---|
| 2015-08-06 | KMCDB | 4214 | 201508062661619 (+20) | 4194 |
| 2015-08-06 | SHPC | 9808 | 201508062661642 (+18) | 9790 |
| 2016-06-09 | NBL | 47511 | …3421197 (+200), …3421198 (+300) | 47011 |
| 2016-07-25 | HIDCL | 45174 | 201607253655687 (+56) | 45118 |

Disposition: `CANDIDATE_CHANGE_TO_CONTROL`, status `NUMERICALLY_VERIFIED`.

## NMB low-price discrepancies — resolved

Single-print outliers verified as **valid recorded executions on a different
price basis**, not erroneous records:

- 2015-11-29 contract `201511292849125`: 4,178 @ 274.0 = 1,144,772
- 2016-07-04 contract `201607043554369`: 455 @ 587.0 = 267,085

Evidence: floorsheet turnover equals the official NEPSE history API turnover
exactly (3,104,379 and ~17,094,640), so the transactions and amounts are real.
Every OHLCV source (Chukul/Srijan/ibliss/SocrateAI — official-history
lineage) reports low 404/789 while carrying identical volume (8,963/21,718),
i.e. the official daily-low aggregation excludes these prints. The recon
`low` (min tape rate) is arithmetically faithful but uses transaction-level
semantics; the `low` field follows official daily-bar semantics → corrected
to control: 404.0 / 789.0. Transaction rows themselves are preserved
unmodified.

## Isolated staging integration

`tools/p309_exact_key_staging.py` applied the six verified corrections to
copies of the five affected `p213_reconstructed_ohlcv_v2` daily CSVs under
`data/staging/p309_exact_key_corrections_2026-12-17/` (gitignored).

- Only the dispositioned field changes per row; dependent raw-tape aggregates
  (`turnover`, `txn_count` for volume rows) are left unchanged and flagged
  `dependent_fields_unchanged` in `p309_staging_manifest.json`.
- Diff vs sources: exactly the six target rows; all other records byte-identical.
- Readback `--verify`: PASS. Idempotent replay: identical output hashes. 
- `--rollback`: removes staging dir after verifying source SHA-256s unmodified.

## Counts

fields numerically verified: 6 · staged corrections: 6 · unchanged records:
all others byte-identical · approvals: 0 · admissions: 0.
