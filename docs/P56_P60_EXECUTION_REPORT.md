# P56–P60 execution record — 2026-11-28

## P56 ATO no-match evidence
ShareSansar FAQ states that when no matchable ATO orders exist, open equals previous close: https://www.sharesansar.com/newsdetail/faq . A historical university-hosted NEPSE system description also records ATO matching and this fallback: https://elibrary.tucl.edu.np/JQ99OgQIizUxyjI9nB0on9OyLkqsGIf4/api/core/bitstreams/9e734f75-e14e-43f5-a017-ddb2c70641a8/content . This is a rule-level finding, not date-specific evidence for SKBBL 2013-10-09. ATO status remains UNKNOWN for all old exceptions unless supported by session-tagged transaction or exchange records.

## P57 Effective-dated session evidence
The 2018 TMS manual screenshot documents 10:30–10:45 pre-open and continuous trading 11:00–15:00: https://content.sharesansar.com/photos/FEB12/Sept%204/TMS_Manual.pdf . Do not apply those times retrospectively without date-specific rule evidence. ATO rule, queued order and executed transaction are distinct.

## P58 Range conflict extraction
Created evidence/inverted_high_low_recovery_ledger_2026-11-28.csv from the 13 source CSVs. It contains 22 rows with High < Low. The earlier 28 count is broader: all records with Close outside [Low,High], including inverted ranges; therefore it is not the same count. No high/low field was swapped or repaired.

## P59 Complete row-level recovery ledger
Created evidence/ohlcv_exception_recovery_ledger_2026-11-28.csv with 1,329 rows from the 13 current source files. Each row contains symbol, date, source blob SHA, source line, OHLC, previous observed close, candidate flags, ATO status UNKNOWN, session scope UNKNOWN, null correction and HOLD status. Per-symbol counts: AHPC 588, SKBBL 379, API 122, MERO 102, SPDL 53, CHL 45, HIDCL 30, RADHI 2, RAWA 2, UAIL 2, UNHPL 2, BGWT 1, HRL 1.

## P60 Session-aware acceptance engine
Added session_aware_ohlc_acceptance.py and test_session_aware_ohlc_acceptance.py. It distinguishes an ATO no-match fallback from an executed ATO open, and refuses unknown ATO status, nonpositive prices, inverted ranges and invalid closes. Even rule-valid cases remain REQUIRES_SOURCE_AND_RULE_VERIFICATION; no promotion is automatic.

## CI and safety
The previous commit 11089d3352e9bbf565d52c1ffd29ad9f9bfa648d passed run 46146594906. Latest CI for commit 35d68c846da359177a03bedf7350d8ac73aefeef has not yet appeared in the PR workflow-run lookup at report time. No raw source data modified; all ledger records HOLD; no corrections or scanner admissions.
