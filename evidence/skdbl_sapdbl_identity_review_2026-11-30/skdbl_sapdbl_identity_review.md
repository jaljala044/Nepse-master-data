# SKDBL / SAPDBL identity review — 2026-11-30

## Conclusion
SAPDBL (security_id 2860) is the surviving post-merger symbol for Saptakoshi Development Bank. Official NEPSE classification has listingDate 2019-09-29 and tradingStartDate/capitalGainBaseDate 2019-09-30, while the first provable executed-trade bar in staged OHLCV is 2019-10-01. These are distinct event types and must not be collapsed.

Original SKDBL remains a legacy/pre-merger identity. The best current first-trading candidate is 2016-04-05 from a contemporaneous ShareSansar report, but original NEPSE listing/first-trade notices and the 2016-04-05 floorsheet are still missing. ShareHub's 2016-02-08 listing claim is unverified; NEPSE Insights' 2016-04-04 event is ambiguous.

## Boundary evidence
- Chukul historydata: SAPDBL.json present, SKDBL.json absent; SAPDBL first bar 2019-10-01, last 2026-11-27, 1602 bars.
- srijan daily: SKDBL 623 rows 2016-04-05→2019-11-20; SAPDBL 1601 rows 2019-10-01→2026-11-27; same-date overlap = 0, but SKDBL residual rows continue after SAPDBL starts and must be quarantined from SAPDBL continuity.
- zeuton: SKDBL absent; SAPDBL starts 2019-11-21.
- menace_full: SAPDBL adjusted/unadjusted present; SKDBL absent.
- sharesansar history: SAPDBL.json present; SKDBL absent.

## Required correction posture
Do not concatenate SKDBL and SAPDBL OHLCV. Treat SAPDBL valid_from as 2019-10-01 first executed trade, with exchange listing reference 2019-09-29 and trading-start reference 2019-09-30. Keep SKDBL as legacy with unresolved last-trading/delisting until primary notices are obtained.

## Blockers
Original NEPSE listing notice, first-trading notice, 2016-04-05 SKDBL floorsheet, opening-price range notice, merger effective-date notice, SKDBL delisting notice, SAPDBL successor listing/security mapping and share-conversion terms.
