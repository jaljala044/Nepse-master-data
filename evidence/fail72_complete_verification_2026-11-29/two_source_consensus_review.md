# tools/two_source_consensus.py review — fail72 follow-up

Scope: review-only. No repository source files were modified.

## Weaknesses to correct

1. VWAP is treated as close evidence. Floorsheet `close_near_vwap` can satisfy close-level agreement even though VWAP/average traded price is not the official closing price.
2. Floorsheet first/last-rate proxies are counted as independent verification sites. They are transaction-order proxies, not OHLC fields, and can be incomplete or non-chronological.
3. `binayabaral` is allowed to count `geometry_valid` alone as a site. Valid geometry is not evidence of the actual traded OHLCV values.
4. `PASS_CLOSE` can be assigned when two sites agree only at close level even if open/high/low geometry is invalid.
5. Adjusted and unadjusted prices are not separated. Merolagani `isAdjust=0/1`, Zeuton `adj_*`, and raw archives must never be compared directly.
6. Pre-opening auction / previous-close conventions are not distinguished from regular-session open. Ledger `open_equals_previous_close` cases need field-level classification, not automatic PASS.
7. Shared-lineage sources are double-counted. ShareSansar/Zeuton/ledger-derived rows can replicate the same upstream error and must not count as independent corroboration.
8. No explicit `price_basis` or `session_phase` columns are emitted, so downstream consumers cannot tell unadjusted vs adjusted or auction vs regular open.

## Regression tests to add before changing logic

- `test_vwap_not_close_evidence`: floorsheet VWAP near ledger close must not produce PASS_CLOSE.
- `test_floorsheet_proxy_not_site`: first/last rate proxies alone must not increment independent site count.
- `test_geometry_valid_not_value_evidence`: binayabaral geometry-only rows must not satisfy OHLC agreement.
- `test_invalid_geometry_blocks_pass_ohlc`: two sources reproducing `open > high` must not PASS_OHLC/OHLCV.
- `test_adjusted_unadjusted_not_mixed`: adjusted Merolagani/Zeuton values must not match unadjusted ledger values.
- `test_preopen_prevclose_documented`: `open == previous_observed_close` must be classified as convention/artifact, not silently PASS.
- `test_shared_lineage_dedup`: Zeuton+ShareSansar+ledger rows count as one lineage group.
- `test_two_independent_field_level`: PASS_HLC requires two independent groups agreeing on high/low/close; PASS_CLOSE requires two independent closes.

## Evidence used for this pass

- Live Merolagani `company/history` `isAdjust=0` and `isAdjust=1` captures for all six symbols.
- Live ShareHub `data/api/v1/price-history` full-history captures for all six symbols.
- Pinned local Chukul historydata, Zeuton `nepse_prices.csv`, and Kaggle floorsheet archives.
- ShareHub monthly LTP cache was inspected for remaining conflicts; it provides close/volume only and has month gaps, so it was not used to create PASS classifications.
