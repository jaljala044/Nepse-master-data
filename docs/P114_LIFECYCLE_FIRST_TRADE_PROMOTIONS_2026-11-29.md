# P114 — Lifecycle first-trade promotions: 7 equities verified

Date: 2026-11-29
Upstream: `jaljala044/nepse-elite-ai-scanner-pro` branch
`p4114/2024-post-boundary-lifecycle-cohort`, head `8a15052d`
(commits on top of previously pinned `f4ae5457`).

## What changed

Following the P113 88-symbol first-trade sweep, seven equities whose
ShareHub monthly LTP first positive-volume date and Chukul first
positive-volume bar agreed exactly **and** whose date is a
`verified_open` session in the pinned session calendar were promoted
from `unverified` to `verified_secondary_first_trade_archive_match`:

| Symbol | listingDate | valid_from (first executed trade) |
|---|---|---|
| GMFBS | 2019-05-13 | 2019-06-06 |
| JSLBB | 2015-10-25 | 2015-12-10 |
| NBL   | 2012-12-02 | 2012-12-17 |
| RSDC  | 2016-12-15 | 2017-02-08 |
| SMATA | 2017-06-01 | 2017-06-19 |
| SMB   | 2018-02-15 | 2018-03-11 |
| VLBS  | 2015-10-14 | 2015-11-09 |

Each row records the Chukul historydata API URI and a note documenting
the dual secondary-archive corroboration. These are secondary-tier
verifications — not exchange-primary certification.

## Remaining unverified (81)

- **ADBL, AHPC, ALICL** — first-trade candidates (2010-09-16,
  2009-11-25, 2010-06-13) predate the 2012-01-01 start of the
  `verified_open` calendar. ShareHub 2007–2011 monthly LTP coverage is
  too sparse (max ~34 symbols/date, median 3) to certify market-wide
  sessions for that period, so these dates cannot currently be
  calendar-verified and remain `unverified`.
- **74 others** — `FIRST_TRADE_REVIEW_NEEDED` from P113: ShareHub
  first-trade dates diverge from official `listingDate` beyond the
  near-listing window, or coverage is ambiguous; require per-symbol
  review or official lifecycle evidence.

## Lifecycle totals after promotion

- verified: **200** (was 193)
  - verified_primary_notice: 119
  - verified_secondary_notice: 41
  - verified_secondary_first_trade_archive_match: 40 (was 33)
- unverified: **81** (was 88)

## Baseline re-pin

`evidence/pr469_baseline/` lifecycle CSV refreshed to upstream head
`8a15052d`; all other baseline artifacts verified byte-identical
between `f4ae5457` and `8a15052d`, so only the lifecycle artifact's
content hash changed. `evidence/pr469_baseline_manifest.json` updated
(head_commit, artifact commit fields, expected status counts).
`lifecycle_baseline.py --manifest evidence/pr469_baseline_manifest.json`
reports `valid: true`, `errors: []`.
`test_lifecycle_baseline.py` real-baseline assertions updated
(193→200 verified, 88→81 unverified). Full suite: 80 tests, OK.

Admission status remains `BLOCKED_PENDING_INDEPENDENT_REVIEW`;
admitted_records = 0 by design.
