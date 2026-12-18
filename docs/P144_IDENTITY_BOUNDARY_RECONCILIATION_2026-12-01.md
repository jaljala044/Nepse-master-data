# P144 — Identity-boundary 8-case reconciliation + archive-disagreement drivers

Date: 2026-12-01 · Repo: `research/v301-master-admission` · Review-only;
`admitted_records=0`; no promotion, no lifecycle status change.

Tool: `tools/p144_identity_boundary_reconciliation.py`
Evidence: `evidence/p144_identity_boundary_reconciliation_2026-12-01.json`

## Task 2 — the eight LIFECYCLE_IDENTITY_BOUNDARY_REVIEW cases

Symbols: CZBIL, GBIME, JBBL, KBL, MNBBL, PCBL, SADBL, SANIMA — all commercial
banks whose exchange `classification_trading_start_date` (2015-09-22 …
2017-11-24) postdates archive first observations (2007–2012).

**Finding: all 8 show continuous Chukul trading through the exchange start
date.** Sessions exist immediately before and on/after each
`tradingStartDate` (≤10-day boundary gap), and the max close jump inside the
±3-session window is 2.0–3.7% — ordinary price action, not an instrument
break. This matches the P123 GBIME/SANIMA finding and **contrasts with NIMB**
(P137), where archives showed a real predecessor/successor discontinuity.

Interpretation (unchanged, still requires primary evidence): the exchange
`tradingStartDate` for these banks marks a corporate event (conversion /
reclassification), not first executed trade; the same ISIN/security_id appears
to have traded continuously. **This is NOT ticker-reuse contamination** — no
evidence of a predecessor entity boundary like NIMB's.

What remains missing for promotion: (a) a primary NEPSE listing/continuity
notice per symbol; (b) pre-2012 coverage to bound the true first trade —
Chukul historydata begins ~2012-01-01 and other archives disagree on earlier
dates (see below); (c) exchange confirmation that the ISIN was unchanged
across the corporate event. Status stays `unverified` for all 8.

| Symbol | ISIN | Sec.ID | Exchange start | Chukul first bar | Continuous | Max jump |
|---|---|---|---|---|---|---|
| CZBIL | NPE011A00004 | 348 | 2017-01-10 | 2012-01-01 | yes | 2.04% |
| GBIME | NPE017A00001 | 341 | 2017-07-26 | 2012-09-09 | yes | 2.25% |
| JBBL | NPE061A00009 | 418 | 2017-11-24 | 2012-01-01 | yes | 2.73% |
| KBL | NPE021A00003 | 142 | 2017-09-06 | 2012-01-01 | yes | 3.39% |
| MNBBL | NPE075A00009 | 474 | 2015-09-22 | 2012-01-01 | yes | 3.48% |
| PCBL | NPE031A00002 | 357 | 2017-07-07 | 2012-01-01 | yes | 3.42% |
| SADBL | NPE093A00002 | 472 | 2017-07-26 | 2012-01-18 | yes | 3.70% |
| SANIMA | NPE032A00000 | 171 | 2017-02-07 | 2012-02-27 | yes | 2.43% |

Per-symbol Chukul SHA-256 and boundary windows are in the evidence JSON.

## Task 3 — archive disagreement drivers (unverified cohort)

Master-data sweep counts 77 `unverified` (stricter than the scanner register's
62 — different snapshot/denominator; both reproduced, neither promoted).
Diagnostic drivers per symbol (multi-label):

- `coverage_boundary_divergence`: **70/77** — archive first-observation dates
  spread >1 year because each archive's coverage starts at a different era.
  "First observed" ≠ "first trade"; disagreement is largely structural.
- `sharesansar_outlier_lineage`: **77/77** — the ShareSansar-lineage archive
  reports 2024-03-04 (its own coverage artifact), never the minimum; zeuton
  replicates that lineage per AGENTS.md. Neither is independent.
- `agreement_only_after_lineage_collapse`: **17/77** — after removing
  ShareSansar-lineage dates, only one distinct date remains; residual
  disagreement is coverage-boundary, not conflicting trades.
- `genuine_date_conflict`: remainder — needs primary or independent
  adjudication; no symbol was resolved by this analysis.

**Conclusion:** the dominant disagreement cause is **missing/differing
coverage boundaries plus known source duplication**, not evidence of
contradictory trading. Ticker-reuse contamination is confirmed only for NIMB
(P137/#529); none of the 8 identity-boundary cases show it. No case was
promoted; all remain blocked on primary NEPSE evidence (listing notices,
contract-level floorsheets pre-2014, ISIN continuity records).

## Prioritized evidence requests (updated)

1. NEPSE security-classification API history / listing notices for the 8
   identity-boundary banks — resolves corporate-event vs first-trade.
2. Pre-2012 daily-bar or floorsheet source for the 27 pre-archive-boundary
   cohort (earliest true first-trade bound).
3. Independent adjudication for the residual genuine-conflict cases after
   lineage collapse.
