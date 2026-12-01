# Session Calendar Extension Evidence — HF Indices Archive (2026-11-29)

## Source

HuggingFace dataset `urekmazino69/Nepse-floorsheet-and-indices`, `indices/`
prefix: **6,429 per-day index CSV.gz files**, 1997-07-20 → 2026-08-26.
Each file holds sector/sub-index rows (`date,sector,open,high,low,close,
absolute_change,percentage_change,...,turnover_values,...,created_at`).

Raw files are staged under `data/staging/hf_indices/` (not committed as
evidence; derived output only). Derived evidence:
`evidence/session_calendar_extension_2026-11-29.csv` + `.json`, produced by
`tools/session_calendar_extension.py`.

## Join result vs pinned session feed
(`evidence/admission_evidence_sessions_2026-11-29.csv`, 4,120 rows)

| classification | count | meaning |
|---|---:|---|
| MATCH_VERIFIED_OPEN | 3,340 | HF index date agrees with VERIFIED_OPEN calendar row |
| UPGRADE_CANDIDATE_PROJECT_ACCEPTED | 236 | HF index published on a PROJECT_ACCEPTED_OPEN date — promotion candidates for upstream adjudication |
| PRE_CALENDAR_COVERAGE | 2,845 | HF index dates 1997-07-20 → 2011-11-30, entirely before the calendar's verified_open coverage (starts 2012-01-01) |
| CALENDAR_GAP_REVIEW | 8 | HF index dates ≥2012 missing from the calendar feed entirely |

Zero `CONFLICT_INDEX_VS_CALENDAR_REVIEW` rows: the archive never publishes an
index on a VERIFIED_CLOSED date — consistent with a real trading calendar.

## Key findings

1. **Pre-2012 coverage exists.** 2,845 index dates (1997→2011) could extend
   the session calendar backwards. This is the evidence needed to unblock
   the ADBL/AHPC/ALICL first-trade candidates that currently fail because
   their best archive dates predate 2012-01-01, and to demote Tier C
   admission candidates whose "gaps" are actually covered sessions.
   Caveat: index publication proves a market session occurred, not that a
   specific security traded — per-security evidence still required.

2. **236 PROJECT_ACCEPTED_OPEN upgrade candidates** (2011-01-02 →
   2021-03-07) where the exchange published index values but the calendar
   only project-accepted the session.

3. **8 post-2012 calendar gaps** where HF has index values but the calendar
   has no row at all: 2012-09-27, 2013-03-03, 2014-02-05, 2014-03-13,
   2016-04-22, 2016-04-23, 2016-09-04, 2016-11-25. The four weekday dates
   (2012-09-27 Thu, 2013-03-03 Sun, 2014-02-05 Wed, 2014-03-13 Thu) are the
   strongest gap candidates; the Fri/Sat ones overlap the weekday anomaly
   below.

4. **Weekday structure confirms Nepal's Sun–Thu trading week.** Files exist
   for ~47 Sundays and ~46 Mon–Thu per year in 2023–2025, zero Fridays.
   Anomalies flagged `NON_TRADING_WEEKDAY_ANOMALY_REVIEW` (36 files):
   Friday clusters in 2016 (2), 2022-05→09 (15, every Friday), 2026-04→08
   (18, every Friday) — possible temporary schedule changes — plus one
   Saturday file (2016-04-23, turnover populated but volume/transactions 0,
   internally inconsistent).

5. **turnover_values only populated from ~2015-02-04.** Earlier files carry
   flat OHLC index fixings (open=high=low=close) with non-zero
   absolute/percentage change — still evidence of an index publication, but
   `hf_any_turnover=False` pre-2015 is expected and is NOT evidence of a
   non-session.

## Status

Review-only derived evidence. The 4,120-row session calendar is unchanged;
no admission impact (`admitted_records=0`). Recommended upstream action:
adjudicate the 236 upgrade candidates and 8 gap dates against primary
NEPSE sources, then evaluate pre-2012 extension as a separate phase.
