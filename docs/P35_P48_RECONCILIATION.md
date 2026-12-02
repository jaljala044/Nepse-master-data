# T01 — PR #35 / PR #48 Reconciliation (2011–2014 window)

Baseline: PR #48 `28ca4055` (move-to-quarantine + builder guards).
Comparator: PR #35 `chore/purge-2011-2014` @ `502ac911` (executed
deletion + `tools/pre2015_window_gate.py` residue detector).
Same window: `2011-01-01 <= d <= 2014-12-31`; supported history starts
2015-01-01. **Neither PR is merged by this document.**

## Conflict register C01–C05

### C01 — Two purge implementations (delete vs preserve)
- PR #35 **deletes** window rows/files (owner-directed executed
  deletion); PR #48 **moves** pure-window files to
  `quarantine/legacy_pre2015/` and archives filtered originals under
  `originals/` — bytes preserved, SHA-256 verified, reversible.
- **Resolution:** complementary, not competing. PR #35 is the
  executed deletion; PR #48 is the preservation/reintroduction
  guard. Merge order recommendation: PR #35 first (its deletions
  subsume the moved files), then PR #48 for machinery + evidence.
  Where both touch the same tracked CSVs the row-level results are
  identical except where noted in C03–C05.

### C02 — Duplicate builder guards
- Both PRs patch the same seven builders. PR #48 adds
  `tools/history_boundary.py::record_in_window` checks; PR #35 has
  its own inline filtering.
- **Resolution:** keep both — they are defense-in-depth and
  semantically identical for ISO dates. `pre2015_window_gate.py`
  (PR #35) is the read-side residue detector; `history_boundary`
  (PR #48) is the write-side guard; `p163_legacy_data_quarantine`
  is the executor. No code conflict; whichever merges second
  rebases trivially.

### C03 — `partially_verified/ohlcv_{monthly,weekly}` residue in PR #35
- PR #35 deleted the three `ohlcv_partial_2012..2014` year files but
  left `ohlcv_monthly.csv`/`ohlcv_weekly.csv` **unfiltered** — they
  still contain 2012–2014 period rows (verified: PR #35 file has
  11,250 monthly rows incl. `2012-01`; PR #48 file has 9,742).
- PR #35's `pre2015_window_gate.py` cannot catch this: its
  `DATE_COLUMNS` lacks `period`, so period-column files are
  invisible to the residue gate — a detection gap.
- **Resolution:** adopt PR #48's filtered files (strictly correct);
  PR #35 should extend its gate's `DATE_COLUMNS` with `period`,
  `iso_week`, `month`, `fiscal_year`, `bs_year_label` (the set used
  by `p163_legacy_data_quarantine.DATE_COLUMNS`).

### C04 — ISO-week boundary semantics (defect found in PR #48, fixed)
- PR #48's `_parse_iso` used `strptime %W`, which is **not**
  ISO-8601: `2015-W01` parsed as 2015-01-05 instead of the correct
  Monday **2014-12-29**, so boundary-straddling week aggregates were
  wrongly kept (10 rows in `verified/ohlcv_weekly`, 37 in
  `partially_verified/ohlcv_weekly`, 12 in
  `sector_rotation_weekly`).
- **Resolution:** fixed on this branch — week parsing now uses
  `date.fromisocalendar`, and week-kind records are excluded when
  the ISO week **overlaps** the window (also removes `2011-W01`,
  which straddles 2010→2011). Affected files re-filtered from their
  archived originals; residual in-window rows = 0
  (`evidence/p163_iso_week_boundary_fix.json`).

### C05 — `corporate_actions_zeuton.csv` fiscal-year rows
- PR #48 initially filtered FY ≤ BS 2070 (145 rows); PR #35 kept all
  6,418 rows.
- **Resolution:** corporate-action records are **reference
  evidence**, not market observations — the T01 directive "keep
  pre-2015 market observations outside active datasets while
  preserving necessary historical reference evidence" supports
  retention, and T03–T06 need CA history. PR #48 now **restores**
  the file unfiltered (matches PR #35). The FY≤2070 rule remains in
  the tool for any future market-record file that uses FY columns,
  but is not applied to `verified/corporate_actions/`.

## Additional reconciliations (beyond C01–C05)

- **`quarantine/ohlcv_quarantined_2011..2014`**: PR #35 deleted these
  tier-D year files (12,703 rows); PR #48 leaves them
  (`already_quarantined`). They are in-window tier-D data — deletion
  is consistent with the purge; no conflict, PR #35's deletion wins.
- **`dataset_parquet/`**: PR #35 regenerated the parquet manifest
  (284→273 entries) and rewrote in-range parquet rows on disk.
  PR #48 does not touch parquet — regenerable via
  `tools/csv_to_parquet.py` after merge; the builder guards prevent
  reintroduction.
- **`data/staging/`**: PR #35 reports a disk-level purge (~465K rows,
  2,158 files + 478 filtered, gitignored — not in the branch).
  PR #48's inventory found **zero** in-window records in staging
  (kaggle/ibliss/srijan/ten_year start ≥2015; menace/aabishkar2 cover
  2020-07→2026; zeuton prices start 2015-01-01). Residual risk:
  5,678 `skip_unparseable` files (no recognized date column) — raw
  sources, retained by policy; unknown formats are rejected from
  *active* datasets because every builder now applies the boundary.
- **Pre-2011 data**: both PRs preserve it — consistent.

## Verification

- `verified/ohlcv_weekly`, `partially_verified/ohlcv_weekly`,
  `sector_rotation_weekly` re-filtered: **0 residual in-window rows**
  (checked with corrected classifier).
- `corporate_actions_zeuton.csv` restored byte-identical to
  `04bed771` (6,418 rows).
- `test_p163_legacy_data_quarantine`: 15/15 OK.
- Full suite: 594/594 OK.
