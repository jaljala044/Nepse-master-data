# Calendar gap resolution & floorsheet gap-fill — 2026-11-29

Follow-up to `CALENDAR_GAP_AND_UPGRADE_ADJUDICATION_2026-11-29.md` and
`SESSION_CALENDAR_EXTENSION_2026-11-29.md`. This pass (1) corroborates the 8
post-2012 calendar-gap dates and 236 upgrade dates against the pinned Chukul
historydata archive and the official NEPSE holiday API, and (2) fills the
floorsheet coverage gaps found in the HF archive using `Shubhamnpk/yonepse`.
Review-only throughout: no calendar mutation, `admitted_records=0`,
`canonical_promotion_allowed=false`.

## 1. Chukul corroboration of gap/upgrade dates

Tool: `tools/gap_upgrade_chukul_corroboration.py`. All 281 Chukul payloads
re-fetched at upstream commit `69e28092` and SHA-256-verified against
`evidence/pr469_baseline/chukul_historydata_2026-11-29_SHA256SUMS`.
Bar timestamps normalized to NPT (+05:45). Output:
`evidence/gap_upgrade_chukul_corroboration_2026-11-29.csv` / `.json`.

### Gap dates (8)

| date | weekday | Chukul symbols with bar | verdict |
|---|---|---:|---|
| 2012-09-27 | Thu | 33 | REAL SESSION — corroborated |
| 2013-03-03 | Sun | 32 | REAL SESSION — corroborated |
| 2014-02-05 | Wed | 47 | REAL SESSION — corroborated |
| 2014-03-13 | Thu | 49 | REAL SESSION — corroborated |
| 2016-04-22 | Fri | 0 | NOT a session — HF anomaly |
| 2016-04-23 | Sat | 0 | NOT a session — HF anomaly |
| 2016-09-04 | Sun | 63 | REAL SESSION — corroborated |
| 2016-11-25 | Fri | 0 | NOT a session — HF anomaly |

Five gap dates now have **two independent evidences** (HF index publication
+ 32–63 symbols of positive-volume Chukul bars): the calendar genuinely
misses these sessions. The three Fri/Sat anomalies have **zero** Chukul bars
across all 281 symbols — they are bad HF index files, not sessions, and
should be excluded from any calendar extension. Adjacency spot-check (ADBL)
confirms bars on gap dates sit inside normal bar sequences.

### Upgrade dates (236)

Only 3 of 236 have Chukul bars (2014-09-18: 22 symbols; 2015-02-26: 25;
2019-09-25: 1) — expected, since Chukul per-symbol history starts at each
symbol's coverage floor (earliest overall 2012-01-01) and most symbols lack
2011–2014 bars. Absence is coverage-limited, not counter-evidence.

### Holiday-API cross-check (11 post-2014 upgrades)

`evidence/post_2014_upgrade_holiday_crosscheck_2026-11-29.json`: all 11
POST_2014_HOLIDAY_API_CROSSCHECK dates (2015×4, 2018×5, 2019×1, 2021×1) are
**non-holidays** per the official NEPSE holiday API parsed responses and all
have HF index publications → strong upgrade candidates.

**Net calendar issues resolved at evidence level:** 5 real missing sessions
identified (4 weekday pre-2015 + 2016-09-04), 3 HF anomalies quarantined,
11 upgrades strengthened, 225 pre-2015 upgrades still need primary evidence.

## 2. Floorsheet coverage gaps — filled

HF `floorsheet/` (603 files, 2024-01-02→2026-08-26) joined against the
session feed via `tools/floorsheet_coverage.py` →
`evidence/hf_floorsheet_coverage_2026-11-29.csv` / `.json`.

- All 603 HF floorsheet dates are `FLOORSHEET_COVERS_VERIFIED_OPEN` —
  **zero conflicts** with VERIFIED_CLOSED dates.
- **9 VERIFIED_OPEN sessions lack HF floorsheet files** (all have HF index
  data, so the sessions are real): 2024-01-01, 2024-01-18, 2024-02-01,
  2024-08-11, 2024-08-15, 2024-09-22, 2025-06-19, 2025-08-18, 2026-07-24.
- **Filled** from `Shubhamnpk/yonepse` `data/floor_sheet/daily/` at commit
  `b7e743859b3bf4534ceedccf2dcba4d52fc55b17` →
  `evidence/hf_floorsheet_gap_fill_yonepse_2026-11-29.json`: every gap date
  has full contract-level floorsheet (67k–311k contracts, 293–348 symbols).
- **Tail extension**: yonepse manifest covers 665 sessions through
  2026-11-27; the 57 sessions beyond HF's 2026-08-26 end were fetched →
  `evidence/floorsheet_tail_extension_yonepse_2026-11-29.json`
  (2,607,634 contracts total). Combined coverage now spans
  2024-01-01 → 2026-11-27 continuously.
- Remaining uncovered: calendar sessions 2026-11-28 → 2026-12-30 are
  future-scheduled VERIFIED rows — no floorsheet can exist yet.

Raw staged data (gitignored): `data/staging/hf_floorsheet/` (603 gz,
~800 MB), `data/staging/yonepse_floorsheet_gaps/`,
`data/staging/yonepse_floorsheet_tail/`, `data/staging/chukul_historydata/`
(281 SHA-verified payloads), `data/staging/holiday_api/` (4 years).

## Status

Calendar itself unchanged (upstream-owned); all findings are derived
evidence for upstream adjudication. Floorsheet coverage for 2024+ is now
complete through 2026-11-27 via HF+yonepse union. `admitted_records=0`.
