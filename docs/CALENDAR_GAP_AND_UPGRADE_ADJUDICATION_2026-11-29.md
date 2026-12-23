# Calendar gap & project-accepted upgrade adjudication — 2026-11-29

Follow-up to `SESSION_CALENDAR_EXTENSION_2026-11-29.md`. This pass triages the
8 post-2012 `CALENDAR_GAP_REVIEW` dates and the 236
`UPGRADE_CANDIDATE_PROJECT_ACCEPTED` dates into evidence buckets. Review-only:
no calendar mutation, no admission (`admitted_records=0`,
`canonical_promotion_allowed=false`).

## Evidence files

- `evidence/calendar_gap_adjudication_2026-11-29.csv` / `.json` — 8 gap dates
- `evidence/project_accepted_upgrade_triage_2026-11-29.csv` / `.json` — 236 upgrades

## Gap adjudication (8 dates)

| Classification | Count | Dates |
|---|---:|---|
| STRONG_SESSION_CANDIDATE | 1 | 2016-09-04 (Sun, turnover + NEPSE close 1819.83) |
| WEEKDAY_PRE2015_CANDIDATE_NEEDS_PRIMARY | 4 | 2012-09-27, 2013-03-03, 2014-02-05, 2014-03-13 (weekday, index close present; turnover n/a pre-2015) |
| NON_TRADING_WEEKDAY_ANOMALY_NEEDS_PRIMARY | 3 | 2016-04-22 (Fri), 2016-04-23 (Sat), 2016-11-25 (Fri) — turnover populated but no NEPSE index close |

The single strong candidate (2016-09-04) still requires NEPSE
floorsheet/security-history confirmation before any calendar promotion. The
three Fri/Sat anomalies are likely schedule anomalies or bad upstream files,
not sessions — they must not be promoted without primary evidence. The four
pre-2015 weekday dates need primary NEPSE evidence (holiday API coverage
starts 2015).

## Upgrade triage (236 dates)

| Bucket | Count | Years |
|---|---:|---|
| PRE_2015_NEEDS_PRIMARY | 225 | 2011 (222), 2012 (2), 2014 (1) |
| POST_2014_HOLIDAY_API_CROSSCHECK | 11 | 2015 (4), 2018 (5), 2019 (1), 2021 (1) |

All 236 are Nepal trading weekdays (Sun–Thu); none are Fri/Sat anomalies.
The 11 post-2014 dates can be cross-checked against the NEPSE holiday API
audit (2015–2026); the 225 pre-2015 dates need primary debut/session evidence
because the holiday API audit does not cover those years.

## Remaining blockers

- Primary NEPSE floorsheet/security-history for the 8 gap dates and the 236
  upgrade dates (external acquisition).
- Pre-2012 calendar-extension phase: the 2,845 `PRE_CALENDAR_COVERAGE` index
  dates are candidates only; index publication proves a market session, not
  per-security trading.
- Human release-gate approval remains required before any admission.
