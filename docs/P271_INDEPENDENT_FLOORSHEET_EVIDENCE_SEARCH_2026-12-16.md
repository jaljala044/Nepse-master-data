# P271 — Independent floorsheet evidence search (2015–2016)

**Generated:** 2026-12-16  
**Disposition:** `NOT_FOUND_WITHIN_SEARCH_SCOPE`  
**Scope:** seven exact `FS_DATE_MISSING` dates from P267/P269.

## Result

All seven dates are independently classified as `verified_open`, but no qualifying contract-level floorsheet rows were found in the committed local archive evidence or the public datasets/pages inspected.

| Measure | Result |
|---|---:|
| Target dates | 7 |
| Verified-open dates | 7 |
| Local candidate files in P269 ledger | 21 |
| Header-only floorsheet placeholders | 7 |
| OHLCV/index-only candidates | 14 |
| Qualifying transaction rows | **0** |
| Admitted records | **0** |

The P269 candidate ledger is pinned by Git blob SHA-1 `3ea9480717e9e34ff1d2b0075a1b587eaeed68fb`; the P321 availability ledger is pinned by Git blob SHA-1 `ba257bb7e7ca292a82d8159a90cb3386448e28f3`. Each date has one 61-byte header-only floorsheet placeholder (SHA-256 `b2e6aa3a5c211ff810c32236e04398a179036f9541707919f61b5db55d2ab381`) plus one index file and one EOD OHLCV file. Their individual SHA-256 values and byte lengths are in the accompanying CSV.

**A header-only placeholder is not evidence of no trades.** All seven dates remain verified-open and floorsheet-missing. No OHLCV, index, turnover aggregate, or secondary daily bar was substituted for transaction evidence.

## Exact dates

- 2015-06-01
- 2016-02-21
- 2016-04-05
- 2016-08-08
- 2016-08-09
- 2016-08-10
- 2016-11-30

## Public source search

| Source | Published coverage / grain | Disposition |
|---|---|---|
| [AnkitSanjyal/nepse-market-data](https://huggingface.co/datasets/AnkitSanjyal/nepse-market-data) | Contract-level NEPSE floorsheet from 2026-08-19; EOD history from 1995-07-20 | No target-date floorsheet coverage |
| [urekmazino69/Nepse-floorsheet-and-indices](https://huggingface.co/datasets/urekmazino69/Nepse-floorsheet-and-indices) | Floorsheet 2024-01-02 to 2026-08-26 | No target-date coverage |
| [zeutonx/NEPSE-Data](https://github.com/zeutonx/NEPSE-Data) | ShareSansar EOD history; floorsheet scraper only fetches latest session | README states past floorsheet days cannot be fetched |
| [BishalJoshi/NEPSE](https://huggingface.co/datasets/BishalJoshi/NEPSE) | Daily OHLCV, 1997-07-20 to 2025-10-19 | Not contract-level evidence |
| [srijankarki07/nepse-data](https://github.com/srijankarki07/nepse-data) | Daily end-of-day prices since 2011 | Not contract-level evidence |
| [NepseSignal floorsheet](https://nepsesignal.com/nepse/floorsheet/) | Floorsheet history from 2018 | Starts after target dates |

The per-date CSV records the P269 candidate paths, SHA-256 hashes, byte lengths, P321 `MISSING_FLOORSHEET_ALL_SOURCES` status and zero transaction-row count.

## Search method and limits

1. Reused the historical P269 raw-archive report at commit `cdca662f3c713cb6fe9672d7d71b00b63b29edc3`, `evidence/p269_raw_archive_verification_2026-12-01.json` (Git blob `f519854bec14c885f8b2f2f3d48666b0d5c05e03`). The report records a run command and 17 declared ZIP paths, but it does not contain per-ZIP central-directory member listings or date-level search results. **P271 does not claim those ZIP contents were searched.** The separate `manifests/source_manifest.json` records a 2,678-entry archive inventory; that inventory is not proof of a date-specific ZIP search. No fresh physical archive scan was performed. [Pinned report](https://github.com/jaljala044/Nepse-master-data/blob/cdca662f3c713cb6fe9672d7d71b00b63b29edc3/evidence/p269_raw_archive_verification_2026-12-01.json).
2. Reused P269 raw-candidate metadata and P321 per-date availability, rather than repeating historical collection.
3. Inspected public GitHub/Hugging Face dataset descriptions for contract-level coverage and excluded EOD-only datasets, later-starting floorsheet datasets and latest-session-only scrapers.
4. No private workstation cache was mounted in this execution. Therefore this is a bounded `NOT_FOUND_WITHIN_SEARCH_SCOPE`, not a claim that no copy exists anywhere.

## Safety

- No synthetic/interpolated transactions, estimated turnover, identity inference or silent corrections.
- No no-trade inference from missing files or header-only placeholders.
- No canonical admission, training/backtest eligibility or production promotion.
- `admitted_records=0`; `production_activation=false`.

## Reproducibility

- Local evidence: `evidence/p269_candidate_ledger_2026-12-01.csv` and `evidence/p321_date_availability_2026-12-01.csv` at the exact Git blob pins above.
- Date-level machine-readable output: `evidence/p271_missing_floorsheet_dates_2026-12-16.csv`.
- Public source coverage manifest: `evidence/p271_source_availability_2026-12-16.json`.
