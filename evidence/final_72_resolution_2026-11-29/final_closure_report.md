# Final 72 resolution closure report — 2026-11-29

Scope: the 72 `verdict=FAIL` rows in `evidence/two_source_consensus_2026-11-29.csv`. Review-only; `admitted_records=0` everywhere.

## Inputs reused
- `evidence/fail72_complete_verification_2026-11-29/` generated from live Merolagani `isAdjust=0/1`, live ShareHub `price-history`, pinned Chukul/Zeuton/Kaggle floorsheet evidence.
- `evidence/fail72_final_unresolved_2026-11-29.json` for session/artifact adjudication addenda.
- `evidence/two_source_consensus_2026-11-29.csv` for the 1,257 prior PASS rows.
- Named ZIPs `nepse_historical_verification.zip`, `nepse_phases_1_to_3_followup.zip`, `nepse_72_reconciliation_review.zip` were not present on this machine; work used the already-extracted evidence tree instead of re-collecting.

## Final 72 status
- `VERIFIED_OHLCV_UNADJUSTED`: 58
- `VERIFIED_HLC_UNADJUSTED`: 3
- `OUT_OF_SCOPE_PRE2012`: 2 — AHPC 2010-07-27, AHPC 2011-01-03 separated from primary 2012–2026 scope.
- `REJECTED_NON_SESSION_ARTIFACT`: 1 — API 2016-09-03, verified non-session Saturday artifact; ledger row is not a trading record.
- `UNRESOLVED_SINGLE_SOURCE`: 4 — AHPC 2012-01-19, AHPC 2012-12-12, MERO 2017-05-18, MERO 2017-06-18.
- `UNRESOLVED_FLOORSHEET_ONLY`: 3 — AHPC/API/HIDCL 2018-11-06; contract tape gives bounds/volume/turnover but no independent OHLC publisher.
- `UNRESOLVED_NO_VALID_SOURCE`: 1 — MERO 2017-08-31 verified open session but no valid OHLC source.

Field-level verified candidates: 362 rows in `verified_field_candidates.csv`.

## Revalidation of prior 1,257 PASS rows
`revalidated_1257_records.csv` applies corrected rules:
- `REVALIDATED_PASS_FIELD_LEVEL`: 1,025
- `REVIEW_PROXY_OR_BASIS`: 11
- `REVIEW_CLOSE_ONLY_OR_LTP`: 221
No prior PASS is auto-admitted by this report; review items require field-level evidence replacement.

## Consensus engine
`proposed_consensus_engine.py` implements field-level PASS, independent-group counting, adjusted/unadjusted separation, invalid-geometry rejection, floorsheet-proxy exclusion, and shared-lineage deduplication. `regression_test_results.txt` shows 6/6 PASS.

## Remaining genuine blockers
- Pre-2014 keys lack floorsheet files and have only one independent OHLC publisher.
- 2018-11-06 keys have floorsheet contract evidence but ShareHub/Merolagani/Chukul/ShareHub-history gaps; OHLC open/close remain unproven.
- Adjusted basis still lacks a second independent publisher; only implied ratios are reported, no official factors fabricated.
- No Cloud Browser tool exists here; chart screenshots were not captured.
