# P126 — HF floorsheet ↔ Chukul OHLCV reconciliation (N2 partial)

Date: 2026-11-29

## What was done

`tools/hf_floorsheet_ohlcv_reconciliation.py` streams all 603 pinned HF
floorsheet daily files (`data/staging/hf_floorsheet/*.csv.gz`,
2024-01-02 → 2026-08-26, ~49.7M contract rows), aggregates per-symbol
session rate extremes + share quantity, and joins against the Chukul
historydata extract
(`evidence/admission_source_chukul_2026-11-29.csv`) on (symbol, date).

## Result

- Floorsheet symbol-days total: ~194,792 (185,122 floorsheet-only +
  9,670 joined). The floorsheet-only bulk reflects the Chukul extract's
  sparse 2024+ coverage (only 10,648 of its 272,941 rows are ≥2024),
  not missing floorsheet data.
- Joined comparisons: **9,670 symbol-days**
  - high match: 9,584 / 9,670 (**99.1%**)
  - low match: 8,069 / 9,670 (**83.4%**)
  - volume (share quantity) match: **9,670 / 9,670 (100%)**
- All 1,601 low mismatches have `floorsheet_low < chukul_low`
  (min −820.00) — the same signature as the April-2026 odd-lot prints:
  contract-level minima include prints below the archive session low.
  Concentrated in liquid names (SJLIC 41, UAIL 39, NABIL 34, NLIC 34,
  JBLB 33, NRIC 33, NIFRA 29, NIMB 28).

## Interpretation

Contract-level floorsheet extremes reproduce archive OHLC highs on
99.1% of overlapping days and quantities exactly on 100%. The residual
low-side divergence is systematic (floorsheet min ≤ archive low),
consistent with isolated odd-lot/pre-open prints rather than random
error — the same session-scope ambiguity documented in P109/P119.

Review-only quantification; `admitted_records` remains 0.

## Artifacts

- `evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.json`
- `evidence/hf_floorsheet_ohlcv_reconciliation_2026-11-29.csv` (9,670 rows)
- `tools/hf_floorsheet_ohlcv_reconciliation.py`
