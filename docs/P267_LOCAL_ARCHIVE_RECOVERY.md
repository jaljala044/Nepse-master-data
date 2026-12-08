# P267 Local Archive Recovery Report

13 issue-#12 dates scanned across data/staging (srijan daily, rajeevpaudel/kaggle/nepse_historical floorsheets, hf_indices).

## Dispositions
- RECOVERED (6): 2015-02-18, 2015-02-26, 2015-05-25, 2015-07-26, 2015-12-06, 2015-12-27 — floorsheet tape + recon v2 output already present.
- PARTIAL (7): 2015-06-01, 2016-02-21, 2016-04-05, 2016-08-08, 2016-08-09, 2016-08-10, 2016-11-30 — daily OHLCV bars exist (srijan/nepse-history lineage) but NO floorsheet transaction tape; merolagani floorsheet files are header-only (61 bytes).

## Key findings
- The 6 SESSION_NO_BARS dates were misclassified: full floorsheets (1,480–3,628 rows) exist locally and recon v2 already covers them.
- The 7 FS_DATE_MISSING dates have real trading (nonzero srijan daily bars) but zero transaction-level evidence in any local archive — irreducible tape gap unless official NEPSE tick data is acquired.
- All floorsheet candidates are merolagani_csv lineage (kaggle = nepse_historical = rajeevpaudel byte-identical sizes); not independent corroboration.

## Blockers
- 7 dates lack transaction tape entirely (PARTIAL).
- All recovered evidence is single-lineage; independent floorsheet corroboration still unavailable.

admitted_records=0
