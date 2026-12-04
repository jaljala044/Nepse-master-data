# Chukul Phantom-Date Ingest Filter — upstream spec — 2026-11-29

## Finding

`evidence/chukul_non_session_date_adjudication_2026-11-29.json` +
`evidence/calendar_gap_final_adjudication_2026-11-29.json`:

Chukul history publishes **387 bars on 5 non-session dates** whose OHLC
exactly duplicates an adjacent real session (verified against zeuton;
zero rows for these dates in zeuton, aabishkar2, HF index, and Kaggle
floorsheet):

| phantom date | rows | duplicated session | exact OHLC matches |
|---|---:|---|---:|
| 2015-02-19 | 59 | 2015-02-18 | 58 |
| 2015-12-04 | 54 | (no zeuton match found) | 0 |
| 2015-12-25 | 53 | (no zeuton match found) | 0 |
| 2019-03-09 | 87 | 2019-03-10 | 31 |
| 2021-03-08 | 137 | 2021-03-07 | 133 |

## Recommended upstream rule

At ingest, drop any chukul bar whose NPT trading date is not a
VERIFIED_OPEN session **unless** the date is on the adjudicated
real-session list. Do NOT blanket-drop NOT_IN_CALENDAR dates: the same
check surfaced 5 genuine missing-calendar sessions (2012-09-27,
2013-03-03, 2014-02-05, 2014-03-13, 2016-09-04) where chukul data is
correct and corroborated by the HF index archive.

Real-session candidates pending upstream calendar adjudication:
2012-09-27, 2013-03-03, 2014-02-05, 2014-03-13, 2016-09-04
(224 chukul rows total).

All affected rows are already Tier D via session evidence — no
admission impact; this is a data-quality fix for the upstream scanner.
