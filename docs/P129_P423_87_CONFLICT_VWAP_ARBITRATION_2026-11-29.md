# P129 — P4.23 87-conflict VWAP arbitration (2026-11-29)

Resolves the remaining work on **nepse-smc-data#27** (87 same-date OHLCV
conflicts) and **#31** (2025-07-28 floorsheet reconstruction) using evidence
already staged locally.

## Method

The pinned YONEPSE floorsheet reconstruction (smc-data
`reference/p423_2025-07-28/`) established H/L/V/turnover but left O/C
UNKNOWN because all 170,726 rows have blank `time`. Two new facts close
the gap:

1. **HF floorsheet archive is coverage-identical to the pinned YONEPSE
   blob** — same 170,726 rows, same 44,124,924 shares, same NPR
   19,360,873,034.29 turnover on 2025-07-28. It is a second mirror of the
   same NEPSE-official-API capture (single lineage, noted as caveat).
2. **The archives' `close` is a VWAP, not a last-trade price.** Across all
   247 symbols trading 2025-07-28, the ShareSansar-history close equals
   floorsheet VWAP for 79 exactly and the rest within float/coverage
   tolerance; contract rates never contain the decimal closes
   (e.g. NIMB 233.67) because no contract traded at that price.

## Arbitration rule applied

Per symbol: `vwap = Σ(amount)/Σ(quantity)` over contracts with
**quantity ≥ 10** (odd-lot exclusion — the same signature proven in the
odd-lot low reconciliation). The qty≥10 filter was necessary: raw VWAP
missed 6 canonical closes by small margins; ex-odd-lot VWAP matched all
of them (e.g. CYCL 1861.71 exact, ULBSL 3560.92 vs 3560.91).

## Results — all 87 conflicts dispositioned

| Verdict | Keys |
|---|---|
| CANONICAL_CLOSE_CONFIRMED (SMC/Starter side) | 85 |
| BOTH_WITHIN_TOLERANCE (MANDU, Δ0.02) | 1 |
| EXTERNAL_CLOSE_CONFIRMED_BY_EXCHANGE_PRIMARY (RHGCL 2026-11-19) | 1 |

- On all 86 keys of 2025-07-28, **only `close` differed** between the two
  archives — O/H/L/volume were already identical, so no other field
  needed arbitration.
- The srijankarski07 "external" close is a **different price basis**
  (consistent with last-trade rather than session VWAP) on every key.
- RHGCL 2026-11-19: archived NEPSE `daily-security-prices` response
  (scanner-pro raw capture) reports C=258.00, V=9,054 — confirms the
  secondary/Starter side and marks the SMC row's close+volume invalid
  (`INVALID_SOURCE_ROW` on those fields; O/H/L agree).

## Caveats

- HF and YONEPSE floorsheets share upstream lineage — this is
  primary-origin evidence but a **single** lineage, not two independent
  votes.
- `open` was not reconstructed (no timestamps). Contract-number ordering
  matched archive opens 96% on a 247-symbol probe but was not needed here
  (opens already agreed).
- Dispositions are evidence recommendations; no raw source was mutated
  and `admitted_records` remains 0 pending reviewer sign-off.

Evidence: `evidence/p423_87_conflict_vwap_arbitration_2026-11-29.{csv,json}`
(sha `62ff4472…`), mirrored into `nepse-smc-data/reference/` for the
issue trail.
