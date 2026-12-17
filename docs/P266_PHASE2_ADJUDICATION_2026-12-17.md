# P266 Phase 2 — gap inventory adjudication (issue #12)

Date: 2026-12-17. Branch: `devin/p128-p267-owner-rescan` (PR #151).
Scope: all 2,187 rows of `evidence/p266_gap_inventory_2015_2016_2026-12-01.csv`.
Committed evidence only — no rescan, no new collection.
`admitted_records=0`, `production_activation=false` throughout.

## Method

`tools/p266_phase2_adjudication.py` adjudicates each row against:

- `p213_reconstructed_ohlcv_v2/<date>.csv` — floorsheet-derived OHLCV
  (open = first transaction rate, close = last transaction rate,
  volume/turnover = floorsheet sums, VERIFIED_CONTRACT_ORDER).
- `verified/ohlcv/daily/ohlcv_verified_{year}.csv` — official control.
- Phase-1 staging results (`p267_recovered_session_staging`,
  `p128_p267_owner_rescan_disposition`).

OHLCV conflicts are re-adjudicated field-by-field: official `open`
equals the previous verified close → carry artifact (resolved); official
`close` vs recon last-trade inside official range → settlement-vs-last-
print semantic (resolved); anything else → NEEDS_REVIEW.

## Verdict summary (2,187 rows)

| Verdict | Count | Meaning |
|---|---|---|
| RESOLVED_SEMANTIC_DIFFERENCE | 878 | open-carry / close-semantics explained vs floorsheet-derived truth |
| NEEDS_REVIEW | 474 | unexplained field diffs (mostly open where no prev-close evidence exists) |
| FLOORSHEET_PRESENT_WITH_TRANSACTIONS | 383 | presence gaps resolved: floorsheet rows exist (txn_count/volume evidence) |
| NO_EVIDENCE_REMAINS | 28 | presence gaps with neither floorsheet recon nor positive-volume bar |
| AMOUNT_ROUNDING_EXCEPTION_QUARANTINED | 204 | sub-1-NPR rate×qty rounding; rows stay excluded |
| DUPLICATE_CONTRACT_QUARANTINED | 173 | duplicate contract IDs; stay quarantined |
| MATERIAL_ARITHMETIC_REVIEW | 1 | single material amount exception |
| STAGED_RESTRICTED_P267 | 6 | SESSION_NO_BARS dates staged in p267 SQLite |
| NOT_FOUND_CONFIRMED | 7 | FS_DATE_MISSING — no floorsheet records anywhere (P271 + rescan) |
| PHANTOM_CONFIRMED_EXCLUDE | 3 | chukul phantom dates confirmed |
| OWNER_REVIEW | 30 | chatgpt-owned categories — proposals only |

## Phase-1 staging updates (same PR)

`tools/p267_recovered_session_staging.py` gained two arbitration tiers:

1. `floorsheet_arbitrated` (94 bars): unique signature matching
   floorsheet volume+turnover.
2. `floorsheet_derived_ohlc` (2 bars): CHCL + PRVU on 2015-02-26 —
   signature whose high/low/close exactly match floorsheet-derived
   recon and whose open differs only by the verified carry artifact.
   Residual volume/turnover excess over floorsheet sums classified
   `odd_lot_suspect` (extra shares × avg price ≈ turnover delta —
   consistent with odd-lot market inclusion).
3. `floorsheet_derived_recon_v2` (7 bars): HBDL ×2, NIBSF1, JEFL,
   NBBL, CVMF, GBBLPO — floorsheet transaction proof exists but no
   archive bar anywhere; recovered from committed recon derivation,
   clearly labelled.

Result: **702 bars, 679 controls, 0 conflicts, 0 material mismatches**
(4 odd_lot_suspect, 12 rounding). Every floorsheet-controlled
symbol-date now has a bar; `unresolved_symbol_date_bars=[]`.

## Residuals (honest, fail-closed)

- 474 OHLCV NEEDS_REVIEW — dominated by `open` diffs where official
  open equals neither recon first-trade nor any verifiable prev close
  (official opening-price semantics vs first print; verified coverage
  gaps prevent carry verification for early-2015 dates).
- 28 presence gaps with no evidence either way.
- 1 material contract arithmetic exception.
- 30 chatgpt-owned rows await owner review.

## Verification

- `python3 -m unittest test_p266_phase2_adjudication
  test_p267_recovered_session_staging` — 18 tests OK.
- `stage` + `verify` on both DBs: read-back matches evidence CSVs;
  `release_scope` CHECK pins admitted=0 / production_activation=0.
- DBs are gitignored derived artifacts, regenerable from committed
  evidence.

## Evidence

- `evidence/p266_phase2_adjudication_2026-12-17.{csv,json}`
- `evidence/p267_recovered_bars_2026-12-01.csv` (702 rows)
- `evidence/p267_recovered_conflicts_2026-12-01.csv` (headers only)
- `evidence/p267_bar_control_mismatches_2026-12-01.csv`
- `data/p267_recovered_sessions.sqlite`,
  `data/p266_phase2_adjudication.sqlite` (gitignored)
