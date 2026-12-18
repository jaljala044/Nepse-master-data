# P163 — Pre-2015 Legacy Data Quarantine and Pipeline Exclusion

Branch: `p163/pre-2015-data-quarantine` (based on `research/v301-master-admission` @ `04bed771`)
Scope: records dated **2011-01-01 through 2014-12-31** only.
Status: `admitted_records=0` unchanged; review-only, no admission or lifecycle changes.

## Policy

- **Supported-history boundary: 2015-01-01.** Market records inside the
  window are `QUARANTINED_LEGACY` / `EXCLUDED_PRE_2015` — an explicit
  exclusion, never silently treated as valid data.
- Records **before 2011** and **on/after 2015-01-01** are untouched.
- Quarantine preserves original bytes: pure-window files are *moved*
  (SHA-256 verified byte-identical); mixed-period files are *filtered
  row-by-row* with the unmodified original archived first under
  `quarantine/legacy_pre2015/originals/`.
- Files are classified by **actual record dates**, never filename.
  Unparseable files are reported and never modified.

## Tool

`tools/p163_legacy_data_quarantine.py`

| Command | Purpose |
|---|---|
| `inventory` | Scan `verified/ unverified/ partially_verified/ quarantine/ data/staging/ dataset_parquet/ calendar/ security_master/ manifests/`; classify each file `move_to_quarantine` / `filter_mixed` / `keep` / `reference_only` / `already_quarantined` / `skip_unparseable`; write `evidence/p163_legacy_data_inventory.json`. |
| `quarantine [--dry-run]` | Execute the plan; write `evidence/p163_quarantine_manifest.json`. Idempotent — reruns skip completed work (`missing_source` for already-moved files). |
| `verify` | Re-hash quarantined files, rescan filtered files for residual window rows, reconcile row counts. |
| `boundary` | Write `evidence/p163_active_dataset_boundary.json`. |

Date handling: ISO `YYYY-MM-DD`, month `YYYY-MM`, ISO week `YYYY-Www`,
and Bikram fiscal-year labels (`2069/2070`, `073/074`). FY records are
excluded only when the fiscal year ends BS ≤ 2070 (fully pre-2015);
FYs ending BS 2071+ contain Jan–Mar 2015 and are conservatively kept.

## Pipeline exclusion (Part C)

`tools/history_boundary.py` is the shared boundary module
(`WINDOW_START/WINDOW_END/SUPPORTED_HISTORY_START`, `record_in_window`).
Wired into every builder that regenerates active datasets, so
regeneration cannot reintroduce excluded records:

- `partition_master_dataset.py` — candidate rows in the window are
  counted as `EXCLUDED_PRE_2015` and not written to any tier partition.
- `build_unverified_ohlcv.py` — window trade dates skipped; count
  reported as `excluded_pre_2015`.
- `resample_ohlcv.py` — weekly/monthly resample skips window rows.
- `build_symbol_views.py` — per-symbol views skip window rows.
- `build_broker_summaries.py` — floorsheet dates inside the window are
  dropped before daily/weekly/monthly aggregation.
- `build_sector_rotation.py`, `build_market_intelligence.py` — window
  rows skipped on read.

Reference datasets (`calendar/trading_calendar.csv`,
`security_master/`, `manifests/`) are inventoried but classified
`reference_only`: session calendars and listing metadata are evidence
attributes, not market records, and P301–P303 session reconciliation
depends on pre-2015 calendar coverage.

## Inventory / quarantine results

`evidence/p163_legacy_data_inventory.json` — **17,792 files** scanned by
actual record dates across `verified/`, `unverified/`,
`partially_verified/`, `quarantine/`, `data/staging/` (17k+ raw source
files), `dataset_parquet/`, `calendar/`, `security_master/`,
`manifests/`.

Actions: **10 moved** (pure-window files), **10 filtered** (mixed-period
files), 18 already-quarantined, 29 reference-only, remainder keep/skip.

| Dataset | Action | Window records |
|---|---|---|
| verified/ohlcv/daily 2012–2014 | moved | 1,725 |
| unverified/ohlcv/daily 2011–2014 | moved | 25,125 |
| partially_verified/ohlcv 2012–2014 | moved | 13,042 |
| verified/ohlcv monthly+weekly | filtered | 855 |
| partially_verified/ohlcv monthly+weekly | filtered | 6,687 |
| verified/floorsheet/bulk_transactions | filtered | 102 |
| verified/market_sentiment/market_breadth_daily | filtered | 592 |
| verified/sector (history + rotations) | filtered | 11,389 |
| verified/corporate_actions zeuton (BS FY ≤2070) | filtered | 145 |

**Total excluded: ~59,662 records.** 202,749 post-window rows retained
in filtered files. `verify` → 20/20 actions OK, zero residual window
rows, hashes reconcile.

Notable findings:
- `verified/ohlcv/by_symbol/*` (204 files) and all `verified/broker/*`
  already contain **zero** 2011–2014 records (min dates ≥2015).
- No `data/staging/` raw archive contains in-window records: kaggle,
  ibliss, srijan, ten_year start ≥2015; menace/aabishkar2/menace_full
  actually cover 2020-07→2026; zeuton prices start 2015-01-01;
  sharesansar history is JSON (non-CSV). The 2011–2014 unverified OHLCV
  rows exist only in the already-built `unverified/` partitions.
- `calendar/`, `security_master/`, `manifests/`, and frozen
  `data/staging/nsfilter_run/` admission-evidence snapshots are
  `reference_only` — session calendars and listing metadata are
  evidence attributes, not market records.

`evidence/p163_quarantine_manifest.json` records per-action
before/after SHA-256, row counts and quarantine paths.

## Scanner repo inspection

`jaljala044/nepse-elite-ai-scanner-pro`: `data/` and `backend/data/`
contain only 2024–2026 evidence/reference artifacts; zero files dated
2011–2014 (verified by filename sweep and directory listing). No
quarantine action required there.

## Recovery / rollback

Every action is reversible:

- Moved files: `quarantine/legacy_pre2015/<original path>` → move back.
- Filtered files: byte-identical original at
  `quarantine/legacy_pre2015/originals/<original path>`; restore over
  the filtered file. Row counts and hashes are in the manifest.
- `python3 tools/p163_legacy_data_quarantine.py verify` confirms
  integrity at any time.

## Tests

`test_p163_legacy_data_quarantine.py` — window boundaries, month/ISO-
week/Bikram-FY classification, pure vs mixed vs keep classification,
move hash preservation, mixed filtering with original archive,
idempotent rerun, pipeline-boundary wiring. Run:
`python3 -m unittest test_p163_legacy_data_quarantine`
