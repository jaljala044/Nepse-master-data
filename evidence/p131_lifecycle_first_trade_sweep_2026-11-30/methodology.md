# P131 lifecycle first-trade sweep methodology

Source contract tape: `data/staging/kaggle_floorsheet/NEPSE_data` (2678 files, archive_start=2014-05-05).
Eligible universe: `security_master/security_master.csv` equities (281).

For each symbol the earliest file containing at least one positive-volume contract (quantity>0 and rate>0) is selected. The full same-day positive contract set is validated for unique contract IDs, YYYYMMDD contract-ID date prefix, row date == file date, positive quantity/rate, amount ~= quantity*rate, and non-empty buyer/seller broker fields. Session status is joined from `calendar/trading_calendar.csv`; only `verified_open`/`verified_exceptional_open` sessions are treated as verified open.

First positive-volume dates are compared with independent staged archives: chukul historydata, srijan daily OHLCV, zeuton, menace unadjusted, ShareSansar history, and ShareHub monthly LTP cache. A proposal requires >=2 independent archives agreeing with the floorsheet first positive date, contract validation PASS, verified-open session, and not being merely the archive-start boundary. Single-source or floorsheet-only results remain review tiers.

SAPDBL is reconciled in sweep output only: first_executed_trade_date=2019-10-01, lifecycle evidence status preserved as verified_secondary_notice, canonical security master unchanged, admitted_records=0.
