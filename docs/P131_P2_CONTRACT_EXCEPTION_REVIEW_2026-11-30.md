# P131/P2 — Contract and historical coverage exception review

Date: 2026-11-30 · Scope: P2 exception items from the lifecycle first-trade sweep. All findings are review-only; `admitted_records=0`.

## Resolved / verified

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

- **2016-09-04 — 110-contract floorsheet shortfall → UNRESOLVED SCOPE HYPOTHESIS** — upstream reported 9,082 transactions vs 8,972 rows written. Local re-analysis (docs/P133 + p01_recovery_session_evidence) produced a hypothesis, not authoritative confirmation, that the shortfall localizes to five instruments outside the equity floorsheet tape scope: **NGBBL 26, RMFL 1, SKDBL 23, TDBL 53, TNBL 7 = 110 contracts**. All five have zero rows in the kaggle floorsheet on 2016-09-04 and adjacent sessions; srijan volumes match provider quantities exactly (TDBL 12,730 / RMFL 10 / NGBBL 13,039 / SKDBL 1,484 / TNBL 1,530). The instrument-exclusion claim rests on secondary staged archives (srijan line), not on an authoritative NEPSE instrument-scope manifest or exchange contract register for 2016-09-04. Until such evidence confirms these instruments were legitimately outside floorsheet publication scope, the shortfall is an open discrepancy and **not** evidence of floorsheet completeness for that session.

- **NPR 0.30 arithmetic exception** — Decimal validation (`|amount − qty×rate| ≤ 0.01`) routes affected symbols to `FLOORSHEET_CONTRACT_VALIDATION_FAIL` (56 symbols). A row-level amount-mismatch ledger is not yet exported; pending.
- **Contract-date prefix exceptions** — YYYYMMDD contract-ID prefix must equal the file date; mismatches fail `validation_pass`. Row-level ledger pending.
- **Duplicate/conflicting contract IDs** — duplicate IDs within or across same-session files fail `unique_contract_ids`; no confirmed conflicting-ID population identified.
- **Invalid broker codes / historical broker identity boundaries** — only syntax validation (integer 1..999) is possible; `broker_identity_status=SYNTAX_ONLY_UNVERIFIED` for all rows because no effective-dated broker master is staged. Identity verification remains an explicit blocker.
- **Incomplete/truncated/header-only floorsheets** — accounted in `floorsheet_file_exceptions.csv` and `exception_accounting`; excluded from `valid_contract_coverage`.

No canonical records admitted, promoted, or merged.
