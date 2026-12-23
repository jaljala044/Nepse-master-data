# Kaggle Historical Floorsheet Gap-Fill — 2026-11-29

## Source

`~/Desktop/Nepse-master-data/NEPSE Historical Floorsheet.zip` (Kaggle,
~1.27 GB) staged to `data/staging/kaggle_floorsheet/NEPSE_data/` —
**2,678 session files, 2014-05-05 → 2026-04-29**, schema
`#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date`.
No time column; open/close proxies use `Transact. No.` order.

## Results

### Pre-2024 gap-key presence re-run
`tools/kaggle_floorsheet_gapfill.py` re-scanned all 1,436
`PRE_2024_NO_FLOORSHEET_SOURCE` keys against the 720 staged files
covering their dates →
`evidence/pre2024_kaggle_floorsheet_2026-11-29.{csv,json}`:

| outcome | keys |
|---|---:|
| `FLOORSHEET_SYMBOL_PRESENT` (trades found, OHLCV derived) | **815** |
| `NO_FLOORSHEET_TRADES` (session traded, symbol absent) | 221 |
| dates without a staged file (all < 2014-05-05, plus ~15 scattered gaps) | 400 keys / 369 dates |

The 815 newly-covered keys now carry raw + board-lot (qty≥10)
OHLCV aggregates — same evidence-only status as the 2024+ floorsheet
derived rows (see FLOORSHEET_DERIVED_OHLCV_ADMISSION_DECISION).
Remaining true source gap: pre-2014-05-05 sessions.

### FAIL-72 residual adjudication
`evidence/fail72_kaggle_floorsheet_2026-11-29.{csv,json}` — floorsheet
extremes for the 20 `NO_VALID_ARCHIVE` keys:

- **9 `OPEN_ARTIFACT_FS_CORROBORATES_HLC`** — ledger open falls outside
  the day's traded range while high/low/close sit inside: same
  prev-close-open signature as the 52 resolved keys.
- **5 `MULTI_FIELD_OUT_OF_RANGE_REVIEW`** — multiple fields outside the
  floorsheet range; likely odd-lot/bad-print contamination or deeper
  ledger errors; review only.
- **6 `NO_FLOORSHEET_FILE`** — all predate 2014-05-05 coverage.

Floorsheet extremes bound but do not confirm exact OHLC; all rows
remain evidence-only, `admitted_records=0`.

## Tests

`test_kaggle_floorsheet_gapfill.py` (5 tests) pins the counts, coverage
window, and derived-OHLCV geometry.
