# P267 — Local Archive Easy-Recovery Scan (13 gap dates)

**Integration note (2026-12-21):** this document was reconciled during the
PR #150 merge into the PR #146 base; the merge kept the PR #146 text.
No historical scan result, date disposition, or admission state was changed
by that integration — this note is metadata only.

Scope: the 7 `FS_DATE_MISSING` + 6 `SESSION_NO_BARS` dates from the
P266 gap inventory (`evidence/p266_gap_inventory_2015_2016_2026-12-01.csv`,
commit `dd0dadf`, draft PR #9). Delivered as **P267** — repo numbers
P256–P266 were already claimed by parallel sessions.

## Method

`tools/p267_local_archive_recovery_scan.py` performs a targeted scan,
not a full historical rescan:

- **Roots**: primary `data/staging/` plus repository mirrors
  (`P267_STAGING` env, `os.pathsep`-separated). This run covered the
  main checkout, the `/private/tmp/nepse-p131-pr` worktree copy, and
  `/Users/mac/Desktop/nepse-master-data` (2026-only floorsheet
  monthly files — no 2015–2016 hits).
- **Matching**: filename tokens (`YYYY-MM-DD`, `YYYY_MM_DD`,
  `YYYYMMDD`) AND content scan for all four date spellings
  (`-`, `_`, compact, `/`) in files ≤400 MB; `.gz` members are
  decompressed on the fly. Other compressed formats are filename-
  checked only.
- **Per-candidate validation**: represented date (parsed date column,
  not filename), source/top-dir classification, symbol coverage,
  row counts, duplicate contract IDs, OHLC geometry (high≥low, positive
  prices), floorsheet quantity×rate≈amount arithmetic. Streaming
  SHA-256 per candidate.
- **Calendar cross-check**: canonical `calendar/trading_calendar.csv`
  status per date.
- **Floorsheet↔OHLCV symbol overlap** for OHLCV-gap dates — floorsheet
  transaction files are the independent lineage (all staged OHLCV
  archives share the NEPSE history API lineage per AGENTS.md).

Decisions recomputed without rescan via
`python3 tools/p267_local_archive_recovery_scan.py decide`.

## Results (2026-12-01)

| Group | Dates | Decision |
|---|---|---|
| SESSION_NO_BARS (ohlcv) | 2015-02-18, 02-26, 05-25, 07-26, 12-06, 12-27 | **RECOVERED** — bars present in staging archives; 96–100% symbol overlap vs same-date floorsheet files |
| FS_DATE_MISSING (floorsheet) | 2015-06-01, 2016-02-21, 04-05, 08-08/09/10, 11-30 | **NOT_FOUND** — per-date floorsheet files exist but contain zero transaction rows (header-only rajeevpaudel placeholders, sha `b2e6aa3a…` per `floorsheet_file_validation.csv`); sessions are `verified_open` via Chukul OHLCV corroboration |

All 13 dates are `verified_open` in the canonical calendar — none are
phantoms, holidays, or label errors. The 6 OHLCV gaps are recoverable
at archive tier (pending admission review — nothing promoted,
`admitted_records=0`). The 7 floorsheet gaps have **no transaction-level
records in any inspected local archive**; recovery requires external
evidence (NEPSE floorsheet captures or an independent floorsheet
provider covering 2015–2016).

## Deliverables

- `P267_LOCAL_ARCHIVE_RECOVERY_REPORT.md` (generated)
- `evidence/p267_local_archive_candidates_2026-12-01.{csv,json}`
- `tools/p267_local_archive_recovery_scan.py`
- `test_p267_local_archive_scan.py` (17 tests)

## Reproduce

```bash
P267_STAGING="/path/to/staging[:mirror/staging...]" \
  python3 tools/p267_local_archive_recovery_scan.py run
python3 -m unittest test_p267_local_archive_scan
```# P267 Local Archive Recovery Report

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