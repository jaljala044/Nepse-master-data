# Unverified historical data audit — 2026-11-29

Scope: OHLCV, broker summary, and floorsheet coverage across the four
repos. "Unverified" = not yet cross-checked against an independent source
or still held in quarantine; nothing below is admitted to production.

## OHLCV

| Item | State | Count |
|---|---|---|
| Lifecycle-verified equities | verified / unverified | 200 / **81** of 281 |
| Exception-ledger quarantine keys | Tier D, awaiting field-level review | 1,329 |
| Repeat-pair endpoints (artifact 14985599288) | quarantined, both endpoints | 148,885 feed rows |
| Admission candidates (exception + ShareSansar + Chukul) | tiered, `admitted=0` | 509,277 (206,242 A / 167,081 C / 135,954 D) |

Blockers: 81 equities need primary listing/first-trade notices (external
archive sweep found no fail-closed promotions; NIMB flagged for upstream
review — Chukul shows bars from 2012-01-01 vs 2023-02-23 candidate).
Repeat pairs need per-pair adjudication (which row is genuine) before any
endpoint can leave quarantine.

## Broker summary

- `nepse-history-starter/scanner_inputs/broker_summary/`: **44 dates**,
  2026-07-24 → 2026-11-25.
- Verified: row-level re-aggregation vs local floorsheets (22,591 pairs,
  0 mismatches) and market-total reconciliation vs
  `market_summary_daily` (44/44 share totals exact, turnover within 0.01).
- Gap: **no coverage before 2026-07-24**. Backfill requires an upstream
  broker_summary archive source; none pinned yet.

## Floorsheet

Raw floorsheet files found across repos (distinct dates):

| Location | Dates |
|---|---|
| scanner-pro `data/raw/acquired/rajeevpaudel-nepse-history/` | 2015-01-04, 2026-11-18, 2026-11-19 |
| master-data `data/staging/samir_floorsheet_2026-04/` | 2026-04-24, 04-27, 04-28, 04-29 |
| smc-data `floorsheet/` | 2026-11-20, 11-23, 11-24 |
| history-starter `scanner_inputs/audit/` | reconciliation JSONs for 2026-11-23/24/25 (shikharsignals API captures, page SHA-256 pinned) |

**~10 distinct sessions covered out of ~4,120 certified sessions**
(≈0.25%). On covered dates broker codes reconcile cleanly against the
CDSC directory (92 codes, all observed codes present).

Available acquisition paths:
- `nepse-smc-data/tools/capture_p435_authenticated_historical_floorsheets.py`
  — nepalstock.com public token flow for historical company floorsheets.
- shikharsignals.com floorsheet API (used for 2026-11-23/24/25 audits).
- samir floorsheet staging pattern (2026-04 batch) for bulk pulls.
- See `docs/HISTORICAL_ACQUISITION_SOURCES_2026-11-29.md` for the full
  survey: yonepse floor_sheet/daily (665 sessions → 2026-11-27), HF
  `urekmazino69` floorsheet+indices (603 floorsheet days, **6,429 index
  days from 1997** — candidate pre-2012 session evidence), and the
  broker-summary gap (no public pre-2026-07-24 archive found).

## Recommended order

1. Floorsheet backfill via the authenticated capture path, prioritized to
   dates overlapping broker_summary (2026-07-24+) and lifecycle-verified
   equities — this is the largest gap and blocks broker-intelligence
   verification.
2. Broker summary backfill pre-2026-07-24 once a pinned upstream archive
   is identified.
3. OHLCV: continue P2 primary-notice collection for the 81 equities;
   schedule repeat-pair adjudication tooling.
