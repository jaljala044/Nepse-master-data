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

### Row-level contract exceptions → RESOLVED (ledger exported)
- **NPR 0.30 arithmetic exception** — `evidence/p131_contract_exception_ledger_2026-11-30/exception_rows.csv` + `docs/P136_P131_CONTRACT_EXCEPTION_LEDGER_AND_FLOORSHEET_COVERAGE_AUDIT_2026-11-30.md`: 2,912 `AMOUNT_ARITHMETIC_MISMATCH` rows; systematic multi-price/VWAP semantics (CSV P2-03).
- **Contract-date prefix exceptions** — same ledger: 36,043 prefix mismatches confined to 3 defective/mislabeled files (CSV P2-04/P2-10).
- **Duplicate/conflicting contract IDs** — same ledger: 2,557 duplicate-ID pairs dominated by degenerate file 2023-02-16 (CSV P2-05).
- **Kaggle floorsheet coverage defects** — `evidence/kaggle_floorsheet_coverage_audit_2026-11-30/`: 116 symbol-missing + 29 undercount dates, two mislabeled files proven; 108/269 sweep windows contain a defective date — all affected symbols remain FAIL-tier, no proposals harmed (CSV P2-09/P2-10).

## Open / blocked

- **2016-09-04 — 110-contract floorsheet shortfall → UNRESOLVED SCOPE HYPOTHESIS** — upstream reported 9,082 transactions vs 8,972 rows written. Local re-analysis (docs/P133 + p01_recovery_session_evidence) produced a hypothesis, not authoritative confirmation, that the shortfall localizes to five instruments outside the equity floorsheet tape scope: **NGBBL 26, RMFL 1, SKDBL 23, TDBL 53, TNBL 7 = 110 contracts**. All five have zero rows in the kaggle floorsheet on 2016-09-04 and adjacent sessions; srijan volumes match provider quantities exactly (TDBL 12,730 / RMFL 10 / NGBBL 13,039 / SKDBL 1,484 / TNBL 1,530). The instrument-exclusion claim rests on secondary staged archives (srijan line), not on an authoritative NEPSE instrument-scope manifest or exchange contract register for 2016-09-04. Until such evidence confirms these instruments were legitimately outside floorsheet publication scope, the shortfall is an open discrepancy and **not** evidence of floorsheet completeness for that session.

- **Invalid broker codes / historical broker identity boundaries** — only syntax validation (integer 1..999) is possible; `broker_identity_status=SYNTAX_ONLY_UNVERIFIED` for all rows because no effective-dated broker master is staged. Identity verification remains an explicit blocker.
- **Incomplete/truncated/header-only floorsheets** — accounted in `floorsheet_file_exceptions.csv` and `exception_accounting`; excluded from `valid_contract_coverage`.

No canonical records admitted, promoted, or merged.
