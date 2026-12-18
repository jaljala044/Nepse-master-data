# P269 supplemental SocrateAI OHLCV candidates

This supplement pins five SocrateAI unadjusted OHLCV daily files at source commit `30de6352e254d19c7fd5758225c625ed4999dbbb`.

Four dates overlap P267 `FS_DATE_MISSING` (2016-02-21, 2016-04-05, 2016-08-10, 2016-11-30); 2016-09-04 is an additional date outside the 13-date P267 set. All five file SHA-256 values match the earlier local capture logs. Row counts are 59, 66, 79, 79 and 79; all symbols are unique, dates match, and OHLC geometry/numeric checks pass.

**These are OHLCV-only candidates, not floorsheet transactions.** They do not recover any transaction rows, do not prove the floorsheet is complete, and do not authorize canonical admission. `floorsheet_rows_recovered=0`, `admitted_records=0`, `production_activation=false`.

The validator can optionally re-hash a local clone of the source repository with `--source-root`. The original P269 report's ZIP inventory discrepancy (17 listed vs 18 claimed) and the external-drive search omission remain separate open items.
