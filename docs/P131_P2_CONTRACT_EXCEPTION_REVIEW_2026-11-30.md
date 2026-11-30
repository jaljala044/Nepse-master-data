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

- **NPR 0.30 arithmetic exception** — Decimal validation (`|amount − qty×rate| ≤ 0.01`) routes affected symbols to `FLOORSHEET_CONTRACT_VALIDATION_FAIL` (56 symbols). A row-level amount-mismatch ledger is not yet exported; pending.
- **Contract-date prefix exceptions** — YYYYMMDD contract-ID prefix must equal the file date; mismatches fail `validation_pass`. Row-level ledger pending.
- **Duplicate/conflicting contract IDs** — duplicate IDs within or across same-session files fail `unique_contract_ids`; no confirmed conflicting-ID population identified.
- **Invalid broker codes / historical broker identity boundaries** — only syntax validation (integer 1..999) is possible; `broker_identity_status=SYNTAX_ONLY_UNVERIFIED` for all rows because no effective-dated broker master is staged. Identity verification remains an explicit blocker.
- **Incomplete/truncated/header-only floorsheets** — accounted in `floorsheet_file_exceptions.csv` and `exception_accounting`; excluded from `valid_contract_coverage`.

No canonical records admitted, promoted, or merged.
