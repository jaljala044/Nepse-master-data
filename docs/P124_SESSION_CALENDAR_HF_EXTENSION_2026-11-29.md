# P124 — Session calendar extended to 1997 via HF NEPSE index archive

Date: 2026-11-29
Upstream: `13127481` on `p4114/2024-post-boundary-lifecycle-cohort`.

## What changed

`tools/session_calendar_extension.py` joined all **6,429 daily NEPSE
index files** (`huggingface:urekmazino69/Nepse-floorsheet-and-indices`,
`indices/*.csv.gz`, coverage 1997-07-20 → 2026-08-26) against the pinned
session calendar → 3,080 adjudication candidates emitted to
`evidence/session_calendar_hf_adjudication_candidates_2026-11-29.csv`
(each row carries the per-file SHA-256 of its `.csv.gz`).

Upstream `nepse_session_calendar.csv` updated:

- **2,844 pre-2011 sessions added** as `verified_open`
  (source_id `NEPSE_INDEX_HF_UREKMAZINO69`): an exchange-published index
  fixing on a date evidences an open session. Coverage now starts
  **1997-07-20** (was 2011-01-02).
- **236 `project_accepted_open` upgraded** to `verified_open`.
- `project_accepted_open` reduced 237 → 1.
- Calendar rows: 4,120 → **6,964**; verified_open 3,390 → **6,470**.

Rationale: index files are exchange-published fixings (stronger than
third-party bar corroboration); per-file hashes make each claim
reproducible. Caveat recorded in row notes: index presence does not
prove every security traded — per-security lifecycle evidence is still
required for record admission.

## Validation

`lifecycle_baseline.py` re-pinned to `13127481`: **valid, 0 errors**.
`MATCH_VERIFIED_OPEN` cross-check: 3,340 HF dates already agreed with
the prior verified calendar — the extension is consistent, not
contradictory. `CALENDAR_GAP_REVIEW`: 8 dates flagged for review
(index file exists where calendar expected closed/absent).

## Unblocked / still blocked

- ADBL (2010-09-16), AHPC (2009-11-25), ALICL (2010-06-13): their
  candidate first-trade dates are now `verified_open` sessions — but
  lifecycle promotion still needs ≥2 independent archives; pre-2012 only
  ShareHub monthly LTP exists → **remain unverified**.
- Tier-C demotion: the ~509k-candidate staging run can now reclassify
  pre-2012 dates off `session_not_verified_open` → worthwhile rerun.
- admitted_records = 0; release gate unchanged.
