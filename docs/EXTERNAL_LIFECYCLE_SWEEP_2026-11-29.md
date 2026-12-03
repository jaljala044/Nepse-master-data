# External lifecycle sweep for remaining unverified equities — 2026-11-29

Scope: the 81 equity rows still `unverified` in the pinned PR #469 baseline at upstream head `8a15052dd2bf5f30463e588a1fa9f16fc50672bd`. This extends the P113 ShareHub/Chukul first-trade sweep and the P114 promotions; it does not replace them.

## Sources checked

- Chukul exact daily bars at the pinned upstream commit (`data/evidence/raw/chukul/historydata/2026-11-29/symbols/{symbol}.json`), SHA-256 cross-checked against the preserved capture report; first positive-volume NPT dates recomputed from raw bars.
- `menaceXnadin/nepse-historical-market-data-csv` unadjusted daily CSVs.
- `Aabishkar2/nepse-data` company-wise daily CSVs.
- Kaggle `zeuton/nepse-stock-market-data` (1995-2026, ShareSansar compilation; zip SHA-256 `1b0b85d4c0bf97883f94a3377168ac03d04ebdd51a7b04d3dab0e16b8b3c7787`).
- Kaggle `ibliss/nepse-data-complete` consulted; coverage starts later for key symbols and is superseded by the zeuton compilation.
- ShareHub monthly LTP first dates are carried from `evidence/lifecycle_first_trade_evidence_88_2026-11-29.csv` (P113) as reference only; sparse pre-2012 monthly coverage is not used as an equal-weight daily archive for promotion review.

Only derived first-positive-volume dates, row counts and SHA-256 digests are stored in `evidence/pr469_external_lifecycle_sweep_2026-11-29.json`; no raw archive bodies are duplicated into this repository.

## Result

- 79/81 unverified symbols have all four daily archives present; 2 have three.
- 77/81 have an exact multi-archive first-positive-volume agreement date; for 61/81 the earliest such agreement falls on a `verified_open` session.
- 22 symbols have three-or-more daily-archive agreement on a `verified_open` date and are listed as `review_candidates` only.
- `ADBL`, `AHPC` and `ALICL` remain blocked because their best first-trade candidates predate the 2012-01-01 start of `verified_open` sessions (P114).
- No remaining symbol has a dated primary/secondary debut notice located in this sweep. Archive agreement alone is not promoted to lifecycle `valid_from` because official `listingDate`/`tradingStartDate` is earlier for most candidates, several archives have symbol-specific coverage starts, and pre-2012 candidate sessions are not `verified_open`.

Upstream head `8a15052d` already promoted the closest listingDate-correlated cases found by the P113/P114 sweep (`GMFBS`, `JSLBB`, `NBL`, `RSDC`, `SMATA`, `SMB`, `VLBS`) to `verified_secondary_first_trade_archive_match`.

Admission remains fail-closed: `admitted_records=0`.
