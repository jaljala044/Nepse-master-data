# P270 — Devin-owned P266 contract-row exception revalidation

Stamp: `2026-12-01` · Branch: `p270/contract-exception-revalidation` · Base: `p269/raw-archive-verification` (`cdca662`)

Research-only. `admitted_records=0`, `production_activation=false`. Staged raw
floorsheets were re-read in place; nothing was modified, admitted, or repaired.

## Scope

P266 gap inventory (`evidence/p266_gap_inventory_2015_2016_2026-12-01.csv`)
assigns 1,730 unresolved gaps to `owner=devin`:

- `CONTRACT_ROW_EXCEPTION` — 378 rows (this task)
- `OHLCV_RECONCILIATION_CONFLICT` — 1,352 rows (blocked, see below)

This task executes the executable portion: **revalidation of all 378 contract
row exceptions against the mounted raw Kaggle floorsheets**. Reproduced
exceptions remain `QUARANTINED_EXCEPTION` pending official floorsheet
correction; nothing is admitted or auto-resolved.

## Method

`tools/p270_contract_exception_revalidation.py` groups the 378 gaps by
`source_file` (30 distinct staged floorsheets, all present under
`data/staging/kaggle_floorsheet/NEPSE_data/`), re-reads each file, and:

- `AMOUNT_ARITHMETIC_MISMATCH` (204): re-parses the ledgered file row, recomputes
  `amount − quantity×rate`, and compares to the ledgered diff.
- `CONTRACT_ID_DUPLICATE` (173): re-counts occurrences of the contract ID in the
  file and checks whether the duplicate rows are identical (ignoring the `#`
  row-index column).
- `BROKER_CODE_SYNTAX_FAIL` (1): re-checks buyer/seller code syntax on the
  ledgered row.

## Results — 378/378 reproduced

| Exception type | Count | Reproduced | Outcome |
|---|---:|---:|---|
| AMOUNT_ARITHMETIC_MISMATCH | 204 | 204 | all diffs **sub-unit** (0.02–0.50, bucket `SUB_UNIT`) |
| CONTRACT_ID_DUPLICATE | 173 | 173 | each contract occurs exactly **2×**, rows **byte-identical** except `#` |
| BROKER_CODE_SYNTAX_FAIL | 1 | 1 | 2015-02-26 LBL `201502262500358` empty seller (already quarantined upstream) |

Key findings:

- **All 204 amount exceptions are sub-unit rounding diffs** (max |diff| = 0.5,
  min = 0.02). They are consistent with source-side rounding, not data
  corruption — but they remain quarantined because admission requires official
  floorsheet correction or authorized tolerance adjudication, neither of which
  exists yet.
- **All 173 contract-ID "duplicates" are exact duplicate rows** — the same
  contract printed twice identically. This indicates source double-emission
  rather than conflicting records; still quarantined pending adjudication on
  whether to count once or twice.
- The single broker-syntax failure is the same 2015-02-26 LBL row already
  ledgered in P131/P266 and preserved by P269.

`proposed_status` for every reproduced row is `QUARANTINE_CONFIRMED`
(`INVESTIGATE_NOT_REPRODUCED` reserved for non-reproductions — none occurred).

## Evidence artifacts

- `evidence/p270_contract_exception_revalidation_2026-12-01.json` — full report
  with per-gap results and per-file SHA-256/bytes/row counts.
- `evidence/p270_contract_exception_revalidation_2026-12-01.csv` — 378-row ledger.
- `tools/p270_contract_exception_revalidation.py` — reproducible verifier
  (`run` / `validate`).
- `test_p270_contract_exception_revalidation.py` — 8 regression tests.

## Remaining devin-owned gaps — externally blocked

`OHLCV_RECONCILIATION_CONFLICT` (1,352 rows) remains **UNRESOLVED and blocked**:
resolution requires an official NEPSE daily-summary control or corporate-action
ex-date adjudication that is not staged locally (P240 notes 362,780
`missing_official_control` symbol-dates; the admitted-tier control is partial).
No official control was fabricated; these stay quarantined/conflict-review.

Other P266 categories are owned by concurrent agents (`gemini`, `chatgpt`) and
were not touched.

## Next steps

- Request/await official floorsheet corrections for the 204 sub-unit amount
  diffs and adjudication guidance for the 173 exact-duplicate emissions.
- Continue OHLCV conflict adjudication only when official NEPSE daily-summary
  controls or CA ex-date evidence become available.
