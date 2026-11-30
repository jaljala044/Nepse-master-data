# P131 lifecycle first-trade sweep methodology

Source contract tape: `data/staging/kaggle_floorsheet/NEPSE_data` (2678 files, archive_start=2014-05-05).
Eligible universe: `security_master/security_master.csv` equities (281).

For each symbol the earliest file containing at least one positive-volume contract (quantity>0 and rate>0) is selected. The full same-day positive contract set is validated for unique contract IDs, YYYYMMDD contract-ID date prefix, row date == file date, positive quantity/rate, amount ~= quantity*rate, and non-empty buyer/seller broker fields on every contract. Session status is joined from `calendar/trading_calendar.csv`; only `verified_open`/`verified_exceptional_open` sessions are treated as verified open.

First positive-volume dates are compared with independent staged archives: chukul historydata, srijan daily OHLCV, zeuton, menace unadjusted, ShareSansar history, and ShareHub monthly LTP cache. Each independent earliest positive-volume date is computed as the minimum date across all rows, independent of source row ordering. Floorsheet files are hashed in `source_hash_manifest.csv`; every independent archive input read is hashed in `independent_source_hash_manifest.csv`. A proposal requires contract validation PASS, verified-open session, lifecycle/identity boundary (permitted/active, not before classification_trading_start_date or lifecycle_valid_from), not merely the archive-start boundary, and >=2 independent archives agreeing with the floorsheet first positive date. Single-source or floorsheet-only results remain review tiers.

SAPDBL is reconciled in sweep output only through the same gates: no symbol-specific override is applied; canonical security master is unchanged and admitted_records=0.
