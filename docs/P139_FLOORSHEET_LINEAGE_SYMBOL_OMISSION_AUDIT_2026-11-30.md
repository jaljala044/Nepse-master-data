# P139 — Floorsheet-lineage symbol-omission audit: HLBSL era defect

Date: 2026-11-30
Status: **DEFECT CHARACTERIZED — review-only; `admitted_records=0`.**

Follow-on to P132 (HLBSL held for review) and P136 (floorsheet coverage
audit). Resolves *why* the P131 sweep's HLBSL `earliest_observed` is
2023-07-23: it is an **archive artifact**, not the first trade.

## Method

`tools/p139_floorsheet_lineage_symbol_omission_audit.py` compares Chukul's
own transaction floorsheet (`data/staging/chukul_floorsheet/bydate`,
2023-01-01→2024-06-30, symbol-keyed) against the kaggle CSV floorsheet on
all **341 overlapping dates**, flagging symbols present in Chukul but
absent from kaggle *before* their first kaggle appearance.

## Findings

- **HLBSL is the only equity with a systematic era omission**: Chukul
  floorsheet records HLBSL transactions on **131 dates, 2023-01-01 →
  2023-07-20**; kaggle (and independently rajeevpaudel + nepse_historical,
  which debut HLBSL on the same date) shows **zero HLBSL rows until
  2023-07-23**, when all three archives begin including it simultaneously.
- Every other symbol's Chukul-only appearances are scattered single-date
  gaps (the defective dates already catalogued in P136) or non-equity
  instruments the CSV lineage legitimately excludes (debentures
  NBLD87/NIBD84/PBD88, promoter shares ILBSP/HLIPO/NIMBPO, bonds).
- NIMB's 8 pre-debut Chukul-only dates (2023-01-01→01-10) are the P137
  predecessor contamination — consistent, now visible at transaction level.

## Verification that HLBSL really traded pre-2023-07-23

- Chukul floorsheet 2023-01-03: 51 HLBSL transactions, qty Σ=2,931 @
  840–856 — exactly matching the Chukul historydata bar (close 850,
  vol 2,931) for the same date.
- 2023-07-23 cross-check: Chukul floorsheet 54 txns / qty 1,779 =
  historydata bar = kaggle floorsheet rows = official-pattern OHLC.
- Symbol-set diff on 2023-01-03: Chukul 257 symbols vs kaggle 255 —
  the only equity differences are HLBSL (traded, omitted by kaggle) and
  NIMB/NBLD87 (non-equity/predecessor cases).

## Lineage caveat (important)

All OHLCV "corroboration" for HLBSL is **single-lineage**: chukul,
menace, aabishkar2/zeuton, sharehub_ltp and sharesansar_history all
return byte-identical OHLCV (verified on 2017-05-31 and 2024-03-04).
They trace to one upstream (NEPSE history API), so they cannot
independently confirm pre-2023-07-23 trading. The transaction-level
floorsheet tapes are the only independent evidence — and they prove
HLBSL traded throughout 2023-01-01→2023-07-20. For 2015→2022 the bars
remain single-lineage-consistent but floorsheet-unverifiable.

## Consequences

- P131 sweep row for HLBSL (`earliest_observed=2023-07-23`,
  `EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW`) must be read as
  *floorsheet-lineage-bounded*, not a market first-trade bound.
- HLBSL `valid_from=2015-10-25` stays `unverified` but is no longer
  contradicted by tape silence — the silence was an archive defect.
  Floorsheet-verified trading exists from at least 2023-01-01; the
  2015 listing date still needs primary listing evidence.
- The defect is bounded: within the compared window HLBSL is the sole
  equity affected; no other lifecycle candidate's first-trade evidence
  is invalidated by era omission.
- Any downstream consumer of kaggle/rajeevpdel/hist floorsheets should
  treat pre-2023-07-23 HLBSL rows as missing and source them from the
  Chukul floorsheet payloads instead.

## Evidence

- `tools/p139_floorsheet_lineage_symbol_omission_audit.py`
- `evidence/floorsheet_lineage_symbol_omission_audit_2026-11-30.{csv,json}`
- `test_p139_floorsheet_lineage_omission.py` (6 tests)
- Prior: `docs/P132_LIFECYCLE_FLOORSHEET_SWEEP_V2_2026-11-30.md`,
  `docs/P136_P131_CONTRACT_EXCEPTION_LEDGER_AND_FLOORSHEET_COVERAGE_AUDIT_2026-11-30.md`,
  `docs/P137_NIMB_TICKER_REUSE_BOUNDARY_2026-11-30.md`
