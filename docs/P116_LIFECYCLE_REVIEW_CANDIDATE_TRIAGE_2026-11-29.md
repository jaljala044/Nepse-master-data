# P116 — Lifecycle review-candidate triage (22 symbols)

Date: 2026-11-29
Input: `evidence/pr469_external_lifecycle_sweep_2026-11-29.json`
(`review_candidates`, 22 symbols) at upstream head `8a15052d`.
Output: `evidence/p116_review_candidate_triage_2026-11-29.json`.

## Method

Re-parsed the pinned Chukul raw payloads
(`nepse-elite-ai-scanner-pro data/evidence/raw/chukul/historydata/2026-11-29/symbols/*.json`)
with NPT (UTC+5:45) timestamp normalization — the sweep's naive UTC
conversion made every Chukul first bar appear one day early. After
normalization, Chukul first-positive-volume dates agree with the sweep's
multi-archive candidate dates for 21/22 symbols.

## Classification

| Bucket | Count | Symbols | Interpretation |
|---|---|---|---|
| LONG_DORMANCY_OR_COVERAGE_BOUNDARY | 17 | ACLBSL, HEI, HLI, LSL, MLBBL, NICA, PMLI, PRIN, RIDI, SALICO, SGIC, SJLIC, SPIL, SRLI, STC, SWMF, UAIL | All four archives start exactly at the candidate date with zero prior bars. listingDate is 1–28 years earlier. Either the security was listed but genuinely did not trade (suspension/pre-trading), or all archives share the same upstream coverage boundary. Cannot distinguish without a primary debut/trading-commencement notice. |
| MODERATE_GAP_REVIEW | 2 | MPFL (112d), NMFBS (65d) | Same pattern, shorter gaps — most plausible "listed then first traded weeks/months later" cases, still HOLD. |
| CANDIDATE_PREDATES_LISTING_DATE | 2 | GBIME, SANIMA | First archive bars (2012-09-08, 2012-02-26) are ~5 years *before* the register's listingDate. Indicates ticker reuse, symbol rename, or an incorrect listingDate — needs upstream register review, not promotion. |
| TICKER_REUSE_SUSPECTED | 1 | NIMB | Resolved on inspection: the sweep itself recorded `dissenting_archives: [chukul]`. Chukul bars 2012-01-01→2023-02-22 conflict with **four** other archives (menaceXnadin, aabishkar2, zeuton, ShareHub) all starting 2023-02-23 — consistent with the NIMB ticker being reassigned to Nepal Investment Mega Bank at its 2023 listing while Chukul retained the prior security's history. The real defect is in the lifecycle register: `listingDate=1987-08-24` and `trading_start_artifact=2017-07-23` contradict a 2023 listing — upstream register correction required before any promotion. |

## Outcome

- **0 promotions.** No review candidate meets the fail-closed bar:
  archive agreement shows *a* first bar, but cannot prove it was the
  *first executed trade* relative to the official listing/trading-start
  record, and 3 symbols show register/archive inconsistencies that must
  be resolved upstream first.
- NIMB is the actionable finding: Chukul's pre-2023 bars almost certainly
  belong to a prior security under a reused ticker (4-vs-1 archive
  agreement favors 2023-02-23), but the lifecycle register's
  `listingDate=1987-08-24` / `trading_start_artifact=2017-07-23` must be
  corrected upstream in `nepse-elite-ai-scanner-pro` before review.
- Lifecycle state unchanged: 200 verified / 81 unverified.
  Admission remains `BLOCKED_PENDING_INDEPENDENT_REVIEW`,
  `admitted_records = 0`.
