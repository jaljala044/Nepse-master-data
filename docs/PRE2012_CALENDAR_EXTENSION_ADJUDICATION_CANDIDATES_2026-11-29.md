# Pre-2012 calendar extension + upgrade adjudication candidates — 2026-11-29

Next-phase artifact built on `SESSION_CALENDAR_EXTENSION_2026-11-29.md` and
`CALENDAR_GAP_AND_UPGRADE_ADJUDICATION_2026-11-29.md`. It consolidates every
HF-index date that could extend or upgrade the pinned session calendar into a
single review-only candidate feed.

## Evidence files

- `evidence/session_calendar_hf_adjudication_candidates_2026-11-29.csv` — 3,080 candidate session rows
- `evidence/session_calendar_hf_candidates_summary_2026-11-29.json` — summary (3,080 rows, 1 HF file skipped)

## Composition

| Source class | Count | Date range |
|---|---:|---|
| PRE_CALENDAR_COVERAGE (pre-2012 index days) | 2,845 | 1997-07-20 → 2011-11-30 |
| UPGRADE_CANDIDATE_PROJECT_ACCEPTED | 236 | 2011-01-02 → 2021-03-07 (221 of these fall in 2011) |
| **Total candidates** | **3,080** | 1997-07-20 → 2021-03-07 |

By calendar era: 3,066 dates < 2012-01-01, 14 dates ≥ 2012-01-01.

## Validation

- All 3,080 rows are Nepal trading weekdays (Sun–Thu); **0** Friday/Saturday.
- **0** duplicate dates.
- Status field is `verified_open` as a *candidate classification* only — it does
  **not** mutate `nepse_session_calendar.csv`.
- Source: `NEPSE_INDEX_HF_UREKMAZINO69`
  (`huggingface:urekmazino69/Nepse-floorsheet-and-indices indices/`), with
  per-file SHA-256 in `raw_evidence_sha256`.

## Caveats (blocking adoption)

- Index publication evidences an exchange-published fixing, **not** per-security
  trading. Each candidate still needs upstream calendar adjudication plus
  per-security evidence before any admission/Tier-C demotion.
- Pre-2015 files carry flat OHLC index fixings (`turnover=False` is expected,
  not evidence of a non-session).
- 1 HF file was skipped during parsing (see summary JSON).

## Status

Review-only. `admitted_records=0`; `canonical_promotion_allowed=false`. Next:
upstream adjudication/adoption of the 3,080 candidates, then the pre-2012
calendar-extension phase to unblock ADBL/AHPC/ALICL and demote Tier-C rows.
