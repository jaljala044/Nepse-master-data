# P110 — Three-source exception evidence collection — 2026-11-29

Collected corroborating field evidence for the 1,329 OHLCV exception-ledger
keys from the three secondary sources already vetted by the project:
ShareHub-derived monthly LTP archive, Chukul unadjusted OHLCV history, and
ShareSansar-derived history JSONs. Every row remains
`HOLD_FIELD_EVIDENCE_ONLY`: corroboration does not rewrite OHLC, does not
establish session scope, and does not admit any exception.

## ShareHub (Shubhamnpk/yonepse monthly LTP) — already complete

Batches 01–11 plus missing-key recoveries and the recent-date comparison now
cover **all 1,329 keys** (see P96–P108 reports). 1,303 monthly-archive LTP
comparisons, 15 alternate-archive recoveries, 11 recent-date rows; 57
LTP≠close divergences preserved.

## Chukul (chukul.com historydata, unadjusted OHLCV)

Tool: `tools/chukul_ohlcv_exception_comparison.py`. Input: the pinned
281-symbol capture committed in `nepse-elite-ai-scanner-pro`
(`data/evidence/raw/chukul/historydata/2026-11-29/`); per-file SHA-256
recorded in `evidence/chukul_exception_comparison_manifest_2026-11-29.json`.
Output: `evidence/chukul_ohlcv_exception_comparison_2026-11-29.csv`.

- Bars found: **1,144 / 1,329** keys.
- Full OHLC exact match: **539**.
- Partial match: **605** — dominated by open-only divergence (530 rows where
  high, low and close match Chukul exactly but the ledger open differs,
  median absolute open delta 7.0). This pattern is consistent with the
  ledger open carrying ATO/previous-close-derived values rather than the
  first contract print; it localizes the anomaly to the open field.
- No Chukul bar: **185** keys — almost all AHPC 2009–2018 (174) plus 11
  scattered MERO/API/SKBBL/HIDCL keys; Chukul coverage does not reach those
  early dates for those symbols.

## ShareSansar (OmitNomis/ShareSansarScraper pinned history JSONs)

Tool: `tools/sharesansar_ohlcv_exception_comparison.py`. Source:
`docs/api/history/{SYMBOL}.json` at ref
`e627168ffb4a9dfd1a56651030140d94baf75422`; coverage begins 2024-03-04, so
only the eleven 2026-04 exception keys are in scope. Per-file git blob SHA
and SHA-256 recorded in the manifest.

- Bars found: **11 / 11**; **full OHLC match on all 11**.
- ShareSansar volumes equal the SamirWagle floorsheet contract quantities
  exactly on all 11 keys (e.g. API 206,969; HRL 74,867), an independent
  cross-source consistency check between two unrelated archives.
- Output: `evidence/sharesansar_ohlcv_exception_comparison_2026-11-29.csv`.

## Net effect

- 539 exception keys now have two-source OHLC agreement; 605 have
  high/low/close agreement with open-field divergence isolated; 185 lack
  Chukul coverage (mostly pre-2019 AHPC).
- The eleven 2026-04 keys are now triple-corroborated (ShareHub LTP,
  Chukul OHLCV, ShareSansar OHLCV+VWAP, SamirWagle contract floorsheet).
- No raw sources mutated, no corrections admitted, admitted count remains 0.
