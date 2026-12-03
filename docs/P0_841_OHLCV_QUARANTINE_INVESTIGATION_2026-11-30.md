# P0 / Issue #5 — OHLCV quarantine reproduction (2026-11-30)

Review-only. `admitted_records: 0`. No source rows repaired, promoted or
canonically admitted.

## 196,784-candidate repeated-adjacent audit — reproduced

Local re-verification of the pinned artifact
(`Nepse-master-data/data/artifacts/repeat_14985599288/`, ZIP SHA-256
`4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67`,
candidate CSV SHA-256 `9fd35b2a154940a25451212a81da02ed213ecfa2107a8a6135486e16adf22db1`):

- 196,784 candidate rows; 196,784 unique (repository, commit, path, csv_line)
  identities.
- Split reproduces exactly: SMC 94,543 = 94,421 baseline-comparable + 120
  calendar-date-gap + 2 invalid-OHLC-bound; History Starter 102,241 =
  102,121 + 120 + 0.
- `scripts/validate_repeated_adjacent_ohlcv.py` on the CSV reports
  `structural_findings: 2`, both `INVALID_OHLC_BOUNDS`, exit 2 (findings
  present, expected).

### The two INVALID_OHLC_BOUNDS findings (file lines 1122, 2735)

| Line | Repo / file | Symbol | Pair | Raw rows (pinned blob `937cfcf`) |
| --- | --- | --- | --- | --- |
| 1122 | nepse-smc-data `AHPC_OHLCV.csv` L303→L304 | AHPC | 2011-06-19 → 2011-06-20 | Both `{O 319, H 325, L 325, C 325, V 16}` — Low above Open; identical bars on consecutive sessions |
| 2735 | nepse-smc-data `API_OHLCV.csv` L190→L191 | API | 2016-09-03 → 2016-09-04 | Both `{O 605, H 647, L 617, C 630, V 4512}` — Low above Open; the 09-03 Saturday row is the phantom duplicate of the proven 09-04 session (see scanner repo PR #525) |

Raw rows extracted via `git show 937cfcf…:03_stock_charts_ohlcv/<file>`; no
source mutation.

## 841 quarantined OHLCV rows — reproduced (PR #511 population)

Re-ran `audit_ohlcv_csv` (PR #511 head `3813e025`) locally over both pinned
archives via `git show`, `start_date=2015-01-01`, scoped to the 281 provisional
equities (`nepse_active_equity_manifest_2026-11-26.csv`):

- SMC @ `17f9fe09`: 525 files, **843** invalid rows total, **841** equity-scoped
  (geometry 837 = 310 low-above + 527 high-below; nonpositive price 4).
- Starter @ `6b8042e`: 525 files, **0** invalid.
- Matches PR #511's published 841 exactly. Per-symbol: SKBBL 284, AHPC 195,
  API 122, MERO 102, SPDL 53, CHL 45, HIDCL 30, RADHI/RAWA/UAIL/UNHPL 2 each,
  BGWT/HRL 1 each. Date range 2015-01-01 → 2026-04-29.
- Four nonpositive rows are all `Open = 0.0`: API 2015-11-18, CHL 2017-08-03,
  HIDCL 2016-07-12, MERO 2016-09-05.
- Row-level detail: `evidence/p0_841_quarantined_ohlcv_rows_2026-11-30.csv`
  (SHA-256 `60eb20368702cf9c81f9aa21bd8923713b5143419e4f6ba8d33d3eac2d1427fe`);
  summary: `evidence/p0_841_quarantined_ohlcv_investigation_2026-11-30.json`
  (SHA-256 `a9050d95702fe0d872cca5a1c4962834f121d721efc9309faf7b0ab6a5777bbc`).

### Population distinctions (preserved)

- **841** = post-2015 provisional-equity-scoped invalid rows at SMC pin
  `17f9fe09` (PR #511 audit).
- **1,331** = full-history, all-file invalid OHLC rows at pin `937cfcf`
  (exception ledger `ohlcv_exception_ledger_run46241401302`).
- Containment verified: every one of the 841 (symbol, date) keys is inside the
  1,331; the ledger adds 490 pre-2015 rows plus 2 post-2015 non-equity rows
  (843 post-2015 total).
- The two `INVALID_OHLC_BOUNDS` repeat-candidates are adjacent-pair findings,
  a third distinct population; API 2016-09-03/04 rows appear in both the 841
  set and the repeat-candidate ledger.

All populations remain `quarantined_unresolved`. No repair, deletion,
forward-fill or canonical promotion performed or authorized.
