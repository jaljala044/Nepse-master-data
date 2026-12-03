# P132 — Lifecycle floorsheet first-trade sweep v2 (provenance-tiered)

Date: 2026-11-30 · Branch: `research/v301-master-admission`

## Scope

Sweep of **all 10 floorsheet contract-tape lineages** for the earliest
positive-volume contract date of every lifecycle symbol (281 equities),
per the evidence safeguard: Kaggle-mirror contract records are exchange-
origin data but **not authenticated primary** — they are classified
`CONTRACT_TAPE_*`, and `PRIMARY_EXECUTION_VERIFIED` is reserved for
cases with official-primary coverage (none qualified: the NEPSE official
price feed only reaches ~12 months back).

## Pipeline

1. `tools/lifecycle_floorsheet_first_trade_sweep.py` — streamed all
   lineage files, emitted per-symbol earliest contract date, lineages
   agreeing at that date, file pins, and a first-pass validation.
   Raw output: `evidence/lifecycle_floorsheet_first_trade_sweep_2026-11-29.{csv,json}`.
2. `tools/lifecycle_sweep_postprocess.py` — two corrections:
   - **Contract-ID dedup**: lineages republishing the same tape
     (e.g. nepse_historical_zip vs rajeevpaudel) were merged naively,
     double-counting every contract and producing 142 false validation
     FAILs. Re-validation dedupes by contract ID per lineage agreement
     set. Result: **zero UNVALIDATED rows**.
   - **Coverage-era flag**: pre-2021 floorsheet files are thin
     (~4–6k contract rows/day vs ~50–124k post-2021) → earliest dates
     before 2021-01-01 are archive lower bounds, tiered
     `*_PARTIAL_ERA_PRE2021`. Dates equal to the archive boundary
     (2014-05-05/06) are flagged `ARCHIVE_BOUNDARY`.

   Output: `evidence/lifecycle_floorsheet_first_trade_sweep_v2_2026-11-29.{csv,json}`

## Results (281 symbols)

| Tier | Count |
|---|---|
| CONTRACT_TAPE_MULTI_LINEAGE_AGREE (full tape, ≥2 lineages, IDs+OHLCV validated) | 81 |
| CONTRACT_TAPE_MULTI_LINEAGE_AGREE_PARTIAL_ERA_PRE2021 | 65 |
| CONTRACT_TAPE_SINGLE_LINEAGE (full tape) | 6 |
| CONTRACT_TAPE_SINGLE_LINEAGE_PARTIAL_ERA_PRE2021 | 129 |
| PRIMARY_EXECUTION_VERIFIED | 0 |

Lifecycle relation: AGREES_VALID_FROM 133 · EARLIER_THAN_LIFECYCLE 67 ·
LATER_THAN_LIFECYCLE 17 · LIFECYCLE_BLANK 64 (41 at archive boundary).

## Promotions (upstream `39780efc`, branch p4114)

Only **post-2021 full-tape, multi-lineage, contract-ID-identical**
LIFECYCLE_BLANK rows with independent OHLCV corroboration were promoted:

| Symbol | ID | First trade | Contracts | Tape agreement | OHLCV agreement |
|---|---|---|---|---|---|
| HEI | 179 | 2022-08-10 | 292, IDs 292/292 | 459.50–509.60, V39,935 | Chukul + srijan exact (O509.6/H509.6/L459.5/C459.5/V39935) |
| SWMF | 706 | 2022-05-12 | 48, IDs 48/48 | 1236.10–1346.00, V1,339 | Chukul + srijan exact (O1346/H1346/L1236.1/C1236.1/V1339) |

Both dates are `VERIFIED_OPEN` sessions. Register status:
`verified_secondary_first_trade_archive_match` — explicitly **not**
exchange-primary certification, per the provenance safeguard.
Evidence: `evidence/lifecycle_contract_tape_promotions_2026-11-29.json`.

**Lifecycle: 219 verified / 62 unverified.**

## Held for review (not promoted)

- **HLBSL** (693): single-lineage tape earliest 2023-01-01 conflicts
  with Chukul OHLCV bars from 2017-05-31 and kaggle mirrors from
  2023-07-23 — probable ticker-reuse/coverage artifact (NIMB precedent).
- **NIMB** (132): single-lineage tape date precedes corrected
  valid_from; identity adjudication needed.
- **RLEL** (9324): multi-lineage tape 2026-03-26 vs valid_from
  2026-03-29 — candidate first-session correction.
- **SAIL** (9301), **SPL** (9147), **UNLB** (9140): multi-lineage tape
  1–8 days after valid_from — possible listing-vs-first-trade gaps.
- 20 partial-era non-boundary LIFECYCLE_BLANK rows and 41
  archive-boundary rows: contract dates are lower bounds only; need
  primary listing notices.

## Admission cascade

Baseline re-pinned to `39780efc` (manifest validates clean; note:
`integrated_at_utc` must stay ≤ admission `as_of` 2026-11-29T12:00Z —
a `2026-11-30` value fail-closes every lifecycle join, same failure
mode as the earlier `available_at` bug). Feeds regenerated
(`--include-chukul`, 509,277 candidates), admission rerun:

- **Tier A: 225,250 → 226,974** (+1,724 from HEI/SWMF)
- B 28,386 / C 117,381 / D 153,607 · reviewed 526,348 · admitted 0
- New gate request sha `aa87450a1f19baa4165c90847ccae2f949e20d1ec959d65ae9c1a7143019513c`
  (supersedes `44e8cf76`; admitted set remains bound to prior approval)
