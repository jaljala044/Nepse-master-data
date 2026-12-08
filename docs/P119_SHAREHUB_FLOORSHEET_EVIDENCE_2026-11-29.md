# P119 — ShareHub floorsheet archive corroboration

Date: 2026-11-29
Source: `Shubhamnpk/yonepse` `data/floor_sheet/daily/YYYY-MM-DD.json`
(also served via `sharehubnepal.com/nepse/floorsheet`), contract-level
floorsheet: contractId, stockId, buyer, seller, qty, rate, amount, time.
Symbol map: `data/floor_sheet/lookups/stocks.json` (647 securities).

## Coverage

`data/floor_sheet/manifest.json`: **665 trading days, 2024-01-01 →
2026-11-27**, retention "no-limit". (`time` column is empty in all
observed payloads — no per-contract timestamps, so session-scope
ambiguity is unchanged vs the SamirWagle floorsheets.)

## Comparison vs exception ledger (11 April-2026 keys)

`evidence/sharehub_floorsheet_ohlcv_comparison_2026-11-29.csv`

- floorsheet **rate_max == ledger high on 11/11**
- floorsheet rate_min < ledger low on 6 keys (API, SPDL, BGWT, HRL,
  RADHI, UAIL) — same pattern as SamirWagle: isolated low-rate prints,
  no timestamps to classify as pre-open/odd-lot
- **quantities match exactly** on all keys (e.g. HRL 74,867; API
  206,969; RADHI 57,510) — both floorsheets derive from the same NEPSE
  contract feed, so this is corroboration of completeness, not fully
  independent field semantics

## HRL 2026-11-19 (decided field)

ShareHub floorsheet: qty 49,184 (exact), rate range 469–488, VWAP
484.64 — identical to the SamirWagle floorsheet figures cited in P112.
The sub-480 prints remain the three quantity-1 odd-lot contracts;
certified low = 480.00 stands. This is a fifth floorsheet observation
consistent with the APPROVED decision.

## Bonus: NIMB identity confirmation

`lookups/stocks.json` stockId 132 = "Nepal Investment Mega Bank
Limited" — confirms the P116 ticker-reuse diagnosis: the 2023 NIMB
listing is Nepal Investment Mega Bank; the lifecycle register's
listingDate=1987-08-24 for security_id 132 is stale/inconsistent and
needs upstream correction.

## Status

Evidence-only. All rows remain HOLD pending the release gate; the
ShareHub floorsheet is now a fifth contract-level source for the
2024+ period.
