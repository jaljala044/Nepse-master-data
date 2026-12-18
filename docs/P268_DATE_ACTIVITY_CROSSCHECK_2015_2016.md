# P268 — 2015–2016 date activity cross-check

**Status: PARTIAL_RESEARCH_ONLY**  
**Parent:** P267 commit `7a91f8ebb1098a87de5389990136e37d4b41809c`  
**Branch:** `p268/date-activity-crosscheck-2015-2016`  
**Canonical admission:** 0

## 1. Concurrency and archive search

P268 issue #14 was open with no comments and no P268 branch/PR at the start of this run. P267 PR #13 remains open and unmerged.

Read-only Git tree inspection covered 11 branches in `jaljala044/Nepse-master-data`: main, research/v301-master-admission, agent3/P162, P132, P131, P150, P151, P152, P256 and P267 branches. **None contains a tracked `data/staging/` file.** The six raw Kaggle floorsheets referenced by P267 are still not present in any inspected committed tree.

Sibling repository checks:
- `jaljala044/nepse-smc-data`: current head `fb14bcab40d641dc91ba17c38a3963286cfcb8eb`; four per-symbol OHLCV CSVs contain rows on the seven target dates, but no target-date raw floorsheet file was found.
- `jaljala044/nepse-history-starter`: head `6b8042e6602efad678743fd585c9b1f960dd0d4a`; no target-date archive/floorsheet file found in its tracked tree.
- `jaljala044/nepse-elite-ai-scanner-pro`: head `69de6d3c9087931027f605f0609524dd12300c19`; contains an existing secondary OHLCV evidence bundle for 2016-04-05, but no original floorsheet.

This is a tracked-repository search, not a search of unmounted local disks or agent workspaces.

## 2. New finding: all seven dates have secondary positive OHLCV activity

The four pinned SMC OHLCV files contain **24 rows with positive volume fields** covering all seven target dates. These are secondary OHLCV observations, not verified transaction evidence:

| Date | Symbols with rows | Positive volume |
|---|---|---:|
| 2015-06-01 | AHPC, SKBBL | Yes |
| 2016-02-21 | AHPC, API, SKBBL | Yes |
| 2016-04-05 | AHPC, API, SKBBL | Yes |
| 2016-08-08 | AHPC, API, HIDCL, SKBBL | Yes |
| 2016-08-09 | AHPC, API, HIDCL, SKBBL | Yes |
| 2016-08-10 | AHPC, API, HIDCL, SKBBL | Yes |
| 2016-11-30 | AHPC, API, HIDCL, SKBBL | Yes |

The source file Git blob IDs and byte sizes are pinned in the JSON and CSV ledger. The four CSVs are committed in `jaljala044/nepse-smc-data` at the exact commit recorded there. Their upstream lineage is not established by the inspected provenance docs, so they are not treated as independent corroboration.

**Data quality warning:** among these 24 rows, 14 have valid OHLC geometry and 10 have invalid geometry under the standard condition `high >= max(open, close)` and `low <= min(open, close)`. Keep all 10 invalid rows visible; do not use them to validate OHLCV or floorsheet totals. In particular, all four sampled rows for **2016-08-09** fail OHLC geometry, so that date has no valid row in this four-symbol sample. Six of seven dates have at least one geometrically valid sampled row. Positive volume fields alone are not proof of a trade, and none of these rows is a count of floorsheet contracts or proof of market-wide completeness.

## 3. Additional 2016-04-05 source bundle

The existing P01 recovery bundle pins a SocrateAI file from upstream commit `70324524df83eaa7c2964441ad4026d6ab00cc7e`:
- 66 unique symbols and 66 positive-volume rows
- 0 invalid OHLC geometry rows
- SHA-256 `8621b030e0e20f003d695f0744fd11b6738322b6ae5045e005777c9cb56884d6`
- 3,125 bytes

It includes `SAPDBL` (316 OHLC, volume 10) and omits `SKDBL`. This is a secondary OHLCV candidate, not a floorsheet. Its upstream collection lineage is not established. **Do not alias SAPDBL to SKDBL or resolve the known ticker identity conflict from this file.**

## 4. Official floorsheet endpoint evidence

Existing P4.35 testing in the SMC repository found that the market-wide endpoint ignored supplied historical business dates in four 2024 tests and returned the current session; the per-company historical route returned HTTP 403. This is not a 2015–2016 test and does not prove those older records are unavailable. It does show that repeating the same public endpoint probe is not a viable recovery method without new evidence or a documented route change.

## 5. Dispositions and unresolved work

- P267 six raw Kaggle files: **still PARTIAL**; 0 raw-byte re-hashes performed.
- P267 seven missing floorsheet dates: **still missing from both committed floorsheet manifests**.
- All seven dates: **secondary records with positive volume fields found**; six dates have at least one geometrically valid sampled row, while 2016-08-09 has zero valid rows in the sample. Do not classify any date as no-trade/holiday from this dataset.
- Floorsheet contract records recovered in P268: **0**.
- Local agent workspaces: inaccessible in this runtime.
- Canonical records admitted: **0**.

Next required execution is with an agent/runtime that has the original Kaggle ZIP or extracted `data/staging/kaggle_floorsheet/NEPSE_data/` mounted. Verify the six P267 hashes byte-for-byte. Search that same archive and any local mirrors for the seven missing dates. Do not infer raw floorsheet from OHLCV rows. If the archive is absent, report the workspace limitation and leave each date unresolved; only then consider permitted external-source research.

## Artifacts

- `docs/P268_DATE_ACTIVITY_CROSSCHECK_2015_2016.md`
- `evidence/p268_date_activity_crosscheck_2015_2016.csv`
- `evidence/p268_date_activity_crosscheck_2015_2016.json`
- `tools/p268_validate_date_activity.py`
- `test_p268_date_activity.py`
