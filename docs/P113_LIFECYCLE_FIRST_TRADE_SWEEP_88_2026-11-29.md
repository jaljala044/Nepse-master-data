# P113 — First-trade evidence sweep for 88 unverified lifecycle symbols — 2026-11-29

## Method

For each of the 88 equities still `unverified` in the PR #469 lifecycle
register, combined three independent date bounds:

- **listingDate / tradingStartDate** from the pinned official NEPSE
  security-classification capture (`pr469_baseline`).
- **Earliest ShareHub monthly-LTP date**: all 237 monthly files
  (`Shubhamnpk/yonepse data/ltp/monthly`, 2007-01 → 2026-11) were fetched and
  indexed per symbol; first/last positive-volume dates recorded. Cached
  under `data/staging/sharehub_ltp_cache/` (untracked; blob SHAs computable
  via `git hash-object`).
- **Earliest Chukul positive-volume bar**: from the pinned 281-symbol
  `historydata` capture (NPT-date converted, descending series scanned from
  the tail).

Output: `evidence/lifecycle_first_trade_evidence_88_2026-11-29.csv`.

## Results

| Classification | Count | Meaning |
|---|---|---|
| `FIRST_TRADE_NEAR_LISTING` | 10 | ShareHub and Chukul first bars both fall within 60 days of official listingDate — strong first-executed-trade candidates |
| `FIRST_TRADE_REVIEW_NEEDED` | 76 | Earliest archive observation is later than listing+60d; may be genuine illiquidity or archive coverage gap — needs per-symbol review |
| `PRE_SHAREHUB_ARCHIVE_BOUNDARY` | 2 | Earliest observation sits at the 2007-01 archive boundary (CHCL, BPCL) — proves trading by 2007 only |

All 88 symbols have ShareHub coverage (first dates 2007-01-01 → 2020-07-29).

## Promotion candidates (10)

ADBL (listing 2010-08-16, first bars ~2010-09), AHPC (2009-11-17 →
2009-11-25), ALICL (2010-04-16 → 2010-06-13), GMFBS, JSLBB, NBL, RSDC,
SMATA, SMB, VLBS — ShareHub and Chukul agree on first-bar dates within days
of each other and near listing. These qualify for
`verified_secondary_first_trade_archive_match` pending upstream register
review; the register itself is pinned upstream and was not modified here.

## Not done / limits

- No `valid_from` values were written; the lifecycle register remains
  193 verified / 88 unverified. Promotion requires the upstream repo owner
  to amend the register and re-pin the baseline.
- The 76 review-needed symbols need per-symbol suspension/illiquidity
  adjudication or deeper archives (srijankarki07 daily coverage begins
  ~2011; ShareHub monthly is the deepest per-symbol source found).
- Chukul "first bar" for pre-2012 listings clusters at its own coverage
  boundary and is not listing evidence.
