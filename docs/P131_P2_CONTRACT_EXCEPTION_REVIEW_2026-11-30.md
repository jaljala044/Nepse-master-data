# P131/P2 — Contract and historical coverage exception review

Date: 2026-11-30 · Scope: P2 exception items from the lifecycle first-trade sweep. All findings are review-only; `admitted_records=0`.

## Resolved / verified

### 2016-09-04 — 110-contract floorsheet shortfall → SCOPE_DIFFERENCE_HYPOTHESIS (110 still missing)
Upstream reported 9,082 transactions vs 8,972 rows written. Local analysis (docs/P133 + p01_recovery_session_evidence) localized the shortfall to five symbols — **NGBBL 26, RMFL 1, SKDBL 23, TDBL 53, TNBL 7 = 110 contracts** — with zero floorsheet rows and srijan volumes matching provider quantities. This establishes a **scope-difference hypothesis only**: it does not prove historical instrument classification or authoritative publisher scope, and the original contract rows are unrecovered. Status remains **110 missing** until authoritative evidence supports the scope explanation.

### 2026-11-18 — recovered tape vs four official controls → VERIFIED MATCH
yonepse floorsheet tail `2026-11-18.json` reconciles **exactly** against the official NEPSE market summary on all four controls:

| Control | Official | yonepse tape |
|---|---|---|
| Contracts | 41,627 | 41,627 |
| Traded securities | 347 | 347 |
| Traded shares | 10,162,605 | 10,162,605 |
| Turnover (NPR) | 4,154,925,107.54 | 4,154,925,107.54 |

All 41,627 rows have positive quantity and rate. `market_summary_daily.csv` independently corroborates shares/turnover/securities/transactions for the same date.

## Open / blocked

Row-level ledgers were produced by P136 (`tools/p131_contract_exception_ledger.py`,
`evidence/p131_contract_exception_ledger_2026-11-30/` — 91.59M rows scanned,
81,658 exception rows):

- **NPR arithmetic exceptions** — `AMOUNT_ARITHMETIC_MISMATCH`: **2,912 rows**
  (2014: 1,729, 2015: 204, 2018: 1, 2020: 978). Amount diffs are small
  decimal residuals (mostly |diff| ≤ 5.00, modal ±0.02–5.0), consistent
  with publisher-side rounding rather than row corruption.
- **Contract-date prefix exceptions** — `CONTRACT_ID_DATE_PREFIX_MISMATCH`:
  **36,043 rows**, concentrated on 2023-02-16 (35,043 — the known
  DEGENERATE_CONTRACT_ID date, P136) plus 2019-10-31/2020-11-04 (500 each —
  the SYNTHETIC_2026_ID mislabeled files).
- **Duplicate/conflicting contract IDs** — `CONTRACT_ID_DUPLICATE`: **38,325
  extra occurrences across 2,557 duplicated session IDs**, dominated by
  2023-02-16 (35,042 — same degenerate-ID date) and five ~500-row dates
  (2021-08-31, 2024-12-22, 2025-02-10, 2025-12-17, 2026-01-12).
- **Broker codes** — `BROKER_CODE_SYNTAX_FAIL`: 36,170 rows, 25,138 of them
  in 2021 — concentrated era suggests a format change, not random corruption.
  Identity verification remains blocked on the missing broker master.
- **Invalid broker codes / historical broker identity boundaries** — only syntax validation (integer 1..999) is possible; `broker_identity_status=SYNTAX_ONLY_UNVERIFIED` for all rows because no effective-dated broker master is staged. Identity verification remains an explicit blocker.
- **Incomplete/truncated/header-only floorsheets** — accounted in `floorsheet_file_exceptions.csv` and `exception_accounting`; excluded from `valid_contract_coverage`. The P136 coverage audit (`evidence/kaggle_floorsheet_coverage_audit_2026-11-30/`) adds 29 ROWS_UNDERCOUNT + 116 SYMBOLS_MISSING + 3 WRONG_CONTENT dates, 325 KG_ONLY and 48 RP_ONLY files.

No canonical records admitted, promoted, or merged.

## Reproducibility verification (2026-12-01, P141)

The P136 ledger was re-executed end-to-end and reproduced **byte-identical**
output: `python3 tools/p131_contract_exception_ledger.py` over
`data/staging/kaggle_floorsheet/NEPSE_data` (2,678 files, 91,589,060 data
rows) regenerated `evidence/p131_contract_exception_ledger_2026-11-30/summary.json`
with `diff`-clean equality to the committed artifact.

Query definitions (all counts above are exact-match reproductions, not
estimates):

- `AMOUNT_ARITHMETIC_MISMATCH` = 2,912 — rows where
  `|amount - quantity*rate| > 0.01` NPR after Decimal parsing; malformed
  numerics are excluded into `MALFORMED_NUMERIC` (152) first.
- `CONTRACT_ID_DATE_PREFIX_MISMATCH` = 36,043 — rows whose normalized
  contract-ID `YYYYMMDD` prefix differs from the file trade date;
  unparseable IDs excluded into `CONTRACT_ID_UNPARSEABLE` (3,670).
- `CONTRACT_ID_DUPLICATE` = 38,325 — extra occurrences (`n-1` per
  duplicated normalized contract ID per session date) across 2,557
  duplicated session IDs; emitted once per containing file with the
  occurrence count in `detail`.

Scope/exclusions: every data row in every staged kaggle floorsheet file,
all symbols (not only the 281 eligible equities); the 29 ROWS_UNDERCOUNT /
116 SYMBOLS_MISSING / 3 WRONG_CONTENT defective files from the P136
coverage audit are scanned as-is — their rows still count toward row-level
exceptions. No rows were repaired, dropped or reclassified; the ledger is
derived evidence with `admitted_records=0`.
