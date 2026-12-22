# P123 — Lifecycle: NMFBS promoted; GBIME/SANIMA/MPFL entity-continuity findings

Date: 2026-11-29
Upstream: `aba4c73d` on `p4114/2024-post-boundary-lifecycle-cohort`.

## NMFBS — PROMOTED (verified_secondary_first_trade_archive_match)

valid_from **2017-02-08**. All five sources agree exactly (Chukul,
menaceXnadin, Aabishkar2, kaggle_zeuton, ShareHub monthly LTP), zero
dissent; Chukul's complete market coverage shows **no bars between the
2016-12-05 listingDate and first trade** — a genuine first executed
trade, not a coverage boundary. Date is a verified_open session.
Same evidentiary standard as the P114 promotions.

## GBIME / SANIMA — HOLD, entity-continuity question

Both show archive first trades (2012-09-09 / 2012-02-27, 4-of-5 archive
agreement, verified_open) that **predate** the exchange classification
listingDate (2017-07-26 / 2017-02-07) — the P116
`CANDIDATE_PREDATES_LISTING_DATE` bucket.

New evidence this pass:

- Chukul bars are **continuous through the listingDate** (no gap, no
  volume discontinuity) — unlike NIMB where archives disagreed.
- NEPSE classification reports `capitalGainBaseDate: 2006-12-29` for
  both ISINs, and listingDate likely marks a later corporate event
  (bank conversion/re-listing) rather than first trading.

Interpretation is genuinely ambiguous: either (a) the ticker/security_id
continued seamlessly and listingDate is a non-trading event, or (b) a
predecessor entity traded under the ticker and the current instrument
inherited the history. All five archives treat each as one continuous
security, which slightly favors (a) — but unlike NMFBS there is no
clean "no bars before listing" proof for the *current* entity. Requires
a primary listing/continuity notice; stays `unverified`.

## MPFL — HOLD

listingDate 2011-10-23 predates the verified_open calendar boundary
(2012-01-01); archive first trade 2012-02-12 (verified_open, 4-of-5
agreement, sparse illiquid trading). Candidate cannot be confirmed as
first trade vs coverage boundary without pre-2012 session evidence.

## State

Lifecycle: **202 verified / 79 unverified** (was 201/80). Baseline
re-pinned to `aba4c73d`, validator clean. admitted_records = 0.
