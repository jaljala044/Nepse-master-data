# P101–P108 execution report — 2026-11-29

Continues the ShareHub monthly LTP archive exception-comparison workstream
(P98–P100 covered AHPC batches 01–03). All remaining uncovered OHLCV exception
ledger keys were processed with `tools/sharehub_ltp_comparison.py`, which
fetches `Shubhamnpk/yonepse` `data/ltp/monthly/YYYY-MM.json` archives and falls
back to dated `srijankarki07/nepse-data` `data/daily/YYYY/YYYY-MM-DD.csv`
files for keys absent from the monthly archive.

## Coverage result

- Uncovered ledger keys at start: 1,078 (1,329 total minus 251 already
  preserved across batches 01–03, the batch03 missing-key recovery, the
  recent-exception comparison, and the AHPC field-evidence rows).
- Windows executed: 8 consecutive 12-month windows, 2012-12-02 through
  2020-08-10.
- Monthly-archive comparison rows written: 1,064.
- Missing-key recovery rows written: 14 (plus the pre-existing batch03 row =
  15 total recovery rows).
- After this run, all 1,329 exception-ledger symbol/date keys have preserved
  LTP/volume field evidence. Duplicate symbol/date keys across evidence
  files: 0, except the two intentional AHPC rows (2010-07-27, 2011-01-03)
  that are deliberately preserved both inside batches 01/02 and in
  `ahpc_sharehub_archive_field_evidence_2026-11-28.csv`.

## Per-batch summary

| Batch | Window | Keys | Compared | Missing |
|---|---|---|---|---|
| 04 | 2012-12-02..2013-12-01 | 100 | 99 | 1 |
| 05 | 2013-12-02..2014-11-30 | 133 | 133 | 0 |
| 06 | 2014-12-08..2015-12-07 | 178 | 175 | 3 |
| 07 | 2015-12-09..2016-12-08 | 228 | 227 | 1 |
| 08 | 2016-12-12..2017-12-11 | 329 | 324 | 5 |
| 09 | 2017-12-12..2018-11-18 | 86 | 82 | 4 |
| 10 | 2018-12-17..2019-09-19 | 7 | 7 | 0 |
| 11 | 2020-01-13..2020-08-10 | 17 | 17 | 0 |

Symbols covered by the new batches: AHPC, SKBBL, API, MERO, SPDL, CHL, HIDCL,
RADHI, UNHPL.
The eleven 2026-dated keys (API, BGWT, HRL, MERO, RADHI, RAWA, SPDL, UAIL,
UNHPL) were already covered by `recent_exception_ltp_comparison_2026-11-28.csv`.

## LTP vs original close

Across all 1,303 monthly-archive comparison rows (batches 01–11), archive LTP
equals the ledger original close on 1,246 rows; 57 rows differ. Every
difference is retained as `HOLD_FIELD_EVIDENCE_ONLY` — LTP is not close, does
not rewrite OHLC, does not establish session scope, and does not admit the
exception rows. Notable divergences include SKBBL 2014-09-18 (archive LTP
1450 vs close 1395) and SKBBL 2017-04-23 (1662 vs 1686).

## Missing-key recovery

All 15 keys absent from the monthly LTP archive were recovered from the dated
alternate `srijankarki07/nepse-data` daily CSVs; every alternate close matched
the ledger original close (`close_matches_original=true`). Recovery rows are
preserved in `sharehub_ltp_missing_key_recovery_batch03/04/06/07/08/09.csv`
with `HOLD_FIELD_EVIDENCE_ONLY` status.

## Safety

No raw source files changed, no corrections admitted, no scanner eligibility
changed, admitted count remains 0. This completes the LTP/volume field-evidence
pass over the exception inventory; OHLC geometry exceptions remain quarantined
pending session/lifecycle and independent-review gates.
