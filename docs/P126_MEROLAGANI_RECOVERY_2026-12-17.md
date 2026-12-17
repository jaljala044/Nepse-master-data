# P126 Merolagani recovery

This investigation is limited to the 31 open post-2015 dates in issue #126. The completed July 24, 2026 implementation from #147 is preserved. The count ledger from #149 is the baseline for the 26 gross shortfalls and the March 6 excess. The four remaining dates have no identified transaction tape in that ledger.

## Collection outcome

All 31 target dates returned the provider's no-results response. January 11 and February 1, 2017 timed out on the first attempt and returned the no-results response on one retry. The [31-date register](../evidence/p126_merolagani_31_date_register_2026-12-17.csv) records each result and response SHA-256. Merolagani supplied zero transaction rows. All dates remain on HOLD and there was no historical database write.

## Collection method

The collector uses the public [Merolagani datewise floorsheet](https://merolagani.com/Floorsheet.aspx) with the Web Forms search and paging controls. A transport check selected a recent non-default session in both MM/DD/YYYY and YYYY/MM/DD formats and verified the returned contract date on the first page. A separate pagination check requested the first two pages and verified the displayed serial ranges. Neither check retained, staged, or reconciled out-of-scope transactions.

For collection, the parser requires the returned date and date prefix on every contract, validates exact arithmetic and whole-share quantities, checks all serial ranges against pagination totals, and rejects duplicate contracts. A provider no-results page is recorded as unavailable source coverage. A request timeout is recorded separately. Review any complete returned tape against the effective-dated security master, segment and daily market controls before considering it reconciled. The SQLite path is isolated and stores source candidates only.

## March 6, 2017

| Source | Contracts | Quantity | Turnover (NPR) |
| --- | ---: | ---: | ---: |
| Kaggle archive extract | 5,450 | 1,492,020 | 719,251,832.68 |
| Existing daily control | 4,906 | 1,252,821 | 655,004,587.00 |
| Kaggle minus daily control | +544 | +239,199 | +64,247,245.68 |
| Srijan archived daily symbol rows | Unavailable | 1,252,821 | 655,004,593.00 |
| Merolagani public form | Unavailable | Unavailable | Unavailable |

The public form echoed the requested March 6 date in both date formats and returned its no-results message both times. These responses have no contract IDs for comparison. The Kaggle extract has 5,450 unique date-prefixed contract IDs and zero per-contract quantity × rate mismatches. Its member SHA-256 is `24d957e126ab18ba944cbd72fa6240f718d851254118e3b7f30697230ba01f21`. The source was the existing [Kaggle archive](https://www.kaggle.com/qramkrishna/nepal-stock-exchange-data).

The [symbol comparison](../evidence/p126_march06_symbol_comparison_2026-12-17.csv) compares the Kaggle extract to the [pinned Srijan daily file](https://github.com/srijankarki07/nepse-data/blob/685c827ffbccfb8c0d3febcf5d85ac1f9c1b167b/data/daily/2017/2017-03-06.csv), SHA-256 `23fb63fc353f394ff70bb8a70ea785d3515abd50b189454f14762233d30906fb`. It yields 120 exact volume and amount matches, six exact volume matches with small amount differences shown in the CSV, 14 daily-only symbols and one archive-only symbol. The per-row arithmetic comparisons use decimals. This is a symbol-level diagnostic without a security-ID join.

The archive-only symbol NCCB has 757 contracts, 297,081 shares and NPR 92,225,591.00. [Contemporaneous ShareSansar coverage](https://www.sharesansar.com/index.php/newsdetail/trading-of-nepal-credit-and-commerce-bank-resumes-after-merger-price-adjusted-to-rs-313-for-16-bonus-share) reports that NCCB trading resumed on March 6 after its merger. That coverage supports keeping the NCCB candidate rows for review and supplies no contract-level control. The retained article HTML has SHA-256 `d22adebd7e070f6ee6f6edc12c03f177522ba45544bf2ce30df402ed615e34ee`. The 14 daily-only symbols account for 57,882 shares and NPR 27,978,345.00 in the Srijan archive. This establishes a source coverage difference while the completeness and segment of the individual contracts remain unresolved. Preserve all 5,450 candidates.

## Archive checks

The Wayback availability lookup for March 6 returned a February 4, 2017 capture. For July 26, August 26 and August 30, 2020 it returned the same August 12, 2020 capture. The September 12, 2019 lookup returned HTTP 503 for the canonical URL. The alternate public hostname returned a September 22, 2019 capture. The bulk capture index returned HTTP 503. None of those checks supplied transaction rows for a target date.

## Reproducibility

```sh
python -m unittest -v test_p126_merolagani
python -m py_compile tools/p126_merolagani.py test_p126_merolagani.py
```

The local full repository suite passed 617 tests and all Python files compiled. The eight targeted collector regressions include a fresh SQLite read-back, an idempotent replay and a failed transaction that rolls back. These tests use fixtures.

The 31-date register reuses the [scanner control matrix](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/b9a21e4dac6b4a74b3a85de7708da1245e01cd87/data/evidence/floorsheet-recovery-2026-12-08/32_date_floorsheet_recovery_matrix.csv) (Git blob `2449705f9f0b046cddb0ec5c00242a7dca80f551`) and the [prior #149 comparison](https://github.com/jaljala044/Nepse-master-data/blob/cd361eda7a66bcda9fbf7b9b219b67ecbd68d772/evidence/p126_gross_contract_gap_2026-12-17.csv). The executor can read staged workspace evidence and lacks the owner's external disk mount. Any private physical Merolagani archives remain unverified here.

Production remains HOLD. AI and BUY remain disabled. Admitted records remain zero.


## Separate daily-OHLCV leads for the four missing tape dates

A read-only search of the accessible ChatGPT Library found `ShareSansar_daily_file_audit.csv`. Its exact raw bytes were materialized and SHA-256 verified as:

`20a4c50aaa72c55e3b37f382a53db630c3bff4e0c9c4acf1202f419b2f7d22a3`

That audit contains daily OHLCV file entries for all four dates whose full floorsheet tapes remain missing:

| Date | Reported daily rows | Date mismatches | Duplicate symbol rows | Invalid value rows |
|---|---:|---:|---:|---:|
| 2019-09-12 | 168 | 0 | 0 | 0 |
| 2020-07-26 | 190 | 0 | 0 | 0 |
| 2020-08-26 | 186 | 0 | 0 | 0 |
| 2020-08-30 | 186 | 0 | 0 | 0 |

The companion ledger `evidence/p126_daily_ohlcv_leads_2026-12-17.csv` records the exact source-relative paths, audit line numbers, audit-reported source-file hashes and payload hashes. The underlying daily CSV files were not present in the accessible Library and their reported hashes have **not** been independently reverified. Their presence in a daily OHLCV audit does not supply transaction-level contract rows, broker identities, full-session floorsheet totals or source-use rights. Therefore these four entries are **OHLCV leads only** and do not close any of the four missing floorsheet tapes or qualify the 31-date floorsheet gap. No records are admitted.


### Second-publisher OHLCV leads — source origin still unverified

At pinned SocrateAI repository commit `ffcc5c12f25a8344ec4e08fe1ff699301ead7c69`, the unadjusted stock OHLCV files also exist for the same four dates. The files were read from the repository and checked for exact trade date, duplicate symbols and basic OHLC bounds:

| Date | SocrateAI rows / unique symbols | Duplicate symbols | Invalid OHLC rows | ShareSansar audit rows |
|---|---:|---:|---:|---:|
| 2019-09-12 | 129 / 129 | 0 | 0 | 168 |
| 2020-07-26 | 148 / 148 | 0 | 0 | 190 |
| 2020-08-26 | 149 / 149 | 0 | 0 | 186 |
| 2020-08-30 | 146 / 146 | 0 | 0 | 186 |

Exact Git blob hashes and source paths are recorded in `evidence/p126_socrateai_ohlcv_leads_2026-12-17.csv`. These counts are not treated as row-level reconciliation: the underlying ShareSansar daily CSV bytes were unavailable, and the two sources have different row counts. The SocrateAI README does not establish the upstream origin for these OHLCV files; source lineage, source rights and independence are therefore **unverified**. These are secondary OHLCV leads only, not independent confirmation of the ShareSansar audit and not floorsheet evidence. No rows are admitted.


### 2020-07-26 dated session-control lead

The accessible `NEPSE_P01_recovery_evidence.zip` was materialized read-only and its archive SHA-256 verified as `57c45295c0ddcf6025b6bd767d898f8348bf86d5e13a72ba81c0ea0645713a18`. Its `P01_Evidence/session_candidates.csv` member SHA-256 is `dd3ee3a9e81882789fb21ed9b2dc2ef4a7dfe91cbdc3ffc628275950c8a9beae`. The 2020-07-26 row records a Nepalpatra report that attributes 190 companies, 4,500,603 shares and NPR 1,942,679,380 turnover to NEPSE; it also notes a Nepal Live report corroborating 190 companies and a 22.40-point index gain, with rounded turnover differing. The row remains `DATED_OPEN_CANDIDATE` and `canonical_approved=false`. This is a dated market-session control lead, not contract-level floorsheet evidence and not a full-session contract reconciliation. It is preserved separately in `evidence/p126_session_control_leads_2026-12-17.csv`.
