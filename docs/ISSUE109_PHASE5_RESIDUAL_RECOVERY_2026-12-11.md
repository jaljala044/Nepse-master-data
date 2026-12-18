# Issue #109 / PR #110 — Phase 5 residual historical recovery (2026-12-11)

Continuation of Phase 4 (`603e797e9`). Phase 5 recovered importer-mappable
OHLCV+turnover observations for previously excluded identities by
deriving fields directly from the pinned original floorsheet staging
archive (`Nepse-master-data/data/staging/nepse_historical_floorsheet/`,
transaction-level — independent evidence lineage per `AGENTS.md`).

`admitted_records=0`, `certified=0`, production HOLD, AI/BUY DISABLED,
$0 expenditure. No evidence rule was weakened; conflicts are preserved,
not resolved by fiat.

## Exception-category overlap (computed before totals)

- `excluded_keys` (3,889) = keys with no mappable source fields:
  3,831 `CANONICAL_OR_MATHEMATICAL_HOLD` + 58 `UNMATCHED`.
- `excluded ∩ volume_conflicts` = 1,737; `excluded ∩ missing_amount` = 58.
- Phase-3 `turnover_conflicts` (3,322) ⊇ all 2,991 register conflicts.
- The 22 unresolved additional-candidate mappings are a subset of the
  excluded set (no math/local/reconstructed rows emitted for them).
- 5,969 no-OHLCV-bounds keys ⊋ excluded set (2,080 have observations but
  lack canonical bounds; flagged `SESSION_COVERAGE_INCOMPLETE`).

## Floorsheet-bounds derivation

`tools/historical_gap_audit/issue109_floorsheet_bounds.py` aggregates each
needed staging floorsheet per `(symbol, trade_date)`:
`volume=ΣQuantity`, `turnover=ΣAmount`, `low=min(Rate)`,
`high=max(Rate)`, `n_trades`, plus `source_file` + `source_sha256`.
Every emitted row is internally consistent by construction.

Run inputs (SHA-256 verified):

- keys: `candidate_package/excluded_keys.csv`
  sha256 `5d3a40d9035942820c9c1941b0bfa63b4ce68874eb97aa400990cd1f88cda95e`
- claims: Phase-3 `integrated_candidate_evidence.csv`
- staging root: `data/staging/nepse_historical_floorsheet/<year>/`

Output: `/Volumes/Untitled 2/NEPSE/recovery_reports/issue109_phase5_floorsheet_bounds_20261211/`
(report copied to `evidence/issue109_phase5_floorsheet_bounds_report_2026-12-11.json`).

Results over 3,889 target keys / 393 distinct dates:

- `DERIVED` 3,625 keys → 3,625 importer rows (all `reconciled` cohort)
- `NO_FLOORSHEET_SYMBOL` 160 (symbol absent from an existing date file)
- 104 keys on 28 dates with no staging file (non-session or uncovered)
- Claim adjudication vs Phase-3 candidate amounts:
  `TURNOVER_MATCH` 3,351 / `TURNOVER_CONFLICT` 228 / `NO_CLAIM` 46 —
  conflicts preserved in `floorsheet_observations.csv`, not suppressed.

## Package v2 + end-to-end diagnostic

`/Volumes/Untitled 2/NEPSE/recovery_reports/issue109_phase5_package_v2/candidate_package/`

- `manifest.json` sha256
  `f30748c276ee0a164128539aab2abfabc439eacb99630d926035ed1bd6c3fe9c`
- 8 sources / 176,636 observations (v1's 173,011 + 3,625 floorsheet rows)
- `package_manifest.json` rewritten in the v1 schema over all files.

`eligibility_diagnostic.py` rerun (`issue109_phase5_run/`, summary in
`evidence/issue109_phase5_run_summary_2026-12-11.json`):

| metric | Phase 4 (v1) | Phase 5 (v2) |
|---|---|---|
| candidate_present | 123,897 | 127,522 |
| current_candidate_missing | 3,880 | 255 |
| observations | 173,020 | 176,645 |
| arithmetic_pass_keys | 123,781 | 127,406 |
| conflicting_keys | 2,991 | 2,991 (preserved) |
| certified / admitted | 0 / 0 | 0 / 0 |
| ledger BLOCKED | 211,311 | 211,311 |

`observed_cohort_counts`: primary 104,031 / reconciled 22,561 / residual 930.

The 22 previously unmapped additional candidates: 19 now DERIVED,
1 `NO_FLOORSHEET_SYMBOL`, 2 on dates without staging files — resolved or
classified, none fabricated.

## Candidate store

`/Volumes/Untitled 2/NEPSE/recovery_reports/issue109_phase5_store/candidate_store/`
imported package v2 in one batch: 176,636 records, `admitted_records=0`.
Idempotent re-import: 176,636 `already_present`, 0 duplicates.

## Remaining unresolved (preserved for Agent 9 / owner review)

- 255 keys with no recoverable floorsheet coverage (160 symbol-absent +
  ~95 on 28 missing date files; 9 covered by owner corrections).
- 228 floorsheet-vs-candidate `TURNOVER_CONFLICT` keys.
- 2,991 register conflicts and 2,916 volume-conflict keys (unchanged,
  preserved).
- 115 `TURNOVER_OUTSIDE_OHLCV_BOUNDS` flags (unchanged).
- 2,080 no-bounds keys that already have observations but lack canonical
  OHLCV bounds (`SESSION_COVERAGE_INCOMPLETE`).
- `INDEPENDENT_LINEAGE_UNVERIFIED` still flags all candidate keys —
  floorsheet-derived rows are transaction-level but await owner lineage
  sign-off; nothing is self-certified.

## Storage exception

Test fixtures use APFS `TMPDIR=/tmp/npse-test-tmp` only where `os.link`
publication semantics are required; all project data and evidence remain
on `/Volumes/Untitled 2/NEPSE/` (exFAT, no hardlinks).
