# P133 — P01 recovery: session evidence for four unresolved dates + Sept-4 shortfall

Date: 2026-11-30 · Repo: `Nepse-master-data` · Evidence: `evidence/p01_recovery_session_evidence_2026-11-30.json`

Scope: backlog items 2–5 from the P01 recovery register. All findings are
**archive-tier** — secondary mirrors/archives of exchange-published data,
not authenticated primary captures. `admitted_records=0`.

## Item 2 — 2016-09-04 floorsheet 110-contract shortfall

Upstream (rajeevpaudel `discrepancies.csv`): grid reported **9,082**
transactions, wrote **8,972** rows, shortfall **110**, status `ok` —
"known upstream row-numbering gaps, not a scraping error."

Local re-analysis of the contract tape (8,972 rows, transaction IDs
`201609043847654`–`201609043856746`):

- **121 transaction IDs absent** inside the sequence span (span 9,093 −
  8,972 present; the extra 11 are boundary effects vs the 9082 report).
- Gaps are **diffuse singletons/mini-blocks spread across the entire
  session**, always inside regions dominated by NIB/NBB — the day's
  highest-frequency symbols. Window attribution: NIB ~69, NBB ~5,
  scattered remainder.
- Reconciled by the five-security finding below: the ~110–121 absent
  transaction IDs are exactly the contract slots the five
  out-of-scope instruments would have occupied, interleaved through
  the active tape — **not** grid rendering loss.

**Alternative lineages: none for the tape itself** — but PR #511's
provider-residuals CSV (`p0-september-2016-provider-residuals.csv`)
localized the shortfall to exactly five securities whose contract counts
sum to 110: **NGBBL 26, RMFL 1, SKDBL 23, TDBL 53, TNBL 7**.

Follow-up verification (this session):

- All five have **zero rows in the kaggle floorsheet on 2016-09-04 and on
  every adjacent session checked** (2016-08-31, 09-01, 09-05, 09-06,
  2017-06-15, 2019-01-15) and **zero hits in a 40-file random sample
  across all archive years** — they are systematically outside the
  floorsheet tape scope, not a date-specific scrape gap.
- The srijan file mislabeled `2016-09-03` (= real 2016-09-04, see below)
  shows volumes matching `provider_quantity` **exactly** for all five
  (TDBL 12,730 / RMFL 10 / NGBBL 13,039 / SKDBL 1,484 / TNBL 1,530).
- None of the five appear in the current 281-equity classification
  snapshot or chukul OHLCV; srijan history shows them trading
  2011–2019 (TNBL, TDBL, NGBBL, RMFL, SKDBL→SAPDBL successor) — consistent
  with non-equity/odd-lot or delisted instruments outside the equity
  floorsheet scrape's symbol universe.

**Conclusion**: the 110-contract "shortfall" is **not missing rows
inside the tape** — it is five instruments entirely outside the equity
floorsheet scope. Provider + srijan OHLCV confirm they traded.
Authoritative scope explanation achieved at archive tier; the equity
floorsheet for 2016-09-04 is complete *for its instrument scope*.

## Items 3–5 — executed-activity evidence

### 2016-04-05 (SKDBL debut)

- HF index mirror (NEPSE endpoint): NEPSE Index C **1375.26**,
  field `986217` = exactly srijan's session share volume.
- **srijan daily: SKDBL first-ever bar 2016-04-05** — O0/H316/L316/C316/
  V10/turnover 3,160. Matches SocrateAI archive SAPDBL row (@316, vol 10)
  **exactly** → two independent archives agree on the executed first
  trade inside the reported 105–316 opening range.
- **Identity continuity SKDBL→SAPDBL**: SKDBL prints 2016-04-05 →
  2019-11-20; SAPDBL prints 2019-10-01 → present. Both tickers
  co-exist Oct–Nov 2019 in the same ~119–141 price band (ticker
  transition), then SKDBL disappears. The lifecycle register's
  SAPDBL `valid_from=2019-10-01` is the *ticker* debut; the *entity*
  first traded as SKDBL on 2016-04-05. A symbol-change lifecycle event
  is the correct register representation (upstream decision).

### 2017-03-06 and 2017-10-17 (session controls)

HF index mirror publishes full NEPSE Index OHLC for both dates:

| Date | NEPSE Index OHLC (HF) | Agrees with |
|---|---|---|
| 2017-03-06 | 1354.34/1371.53/1353.47/**1358.41** | SocrateAI, Artha Bazar, TUCL thesis — triple corroboration |
| 2017-10-17 | 1564.90/1573.91/1552.12/**1559.18** | SocrateAI + Scribd (shared NEPSE-index-feed lineage — not independent) |

srijan session aggregates:

| Date | Symbols | Volume | Turnover (archive sum) |
|---|---|---|---|
| 2017-03-06 | 140 | 1,252,821 | NPR 655,004,593 |
| 2017-10-17 | 161 | 1,386,049 | NPR 608,300,270 |

Turnover remains a **three-way conflict** (Artha Bazar reports
747.3m / 612.09m; HF index field 732.656m / 554.140m; archive sums
655.0m / 608.3m). Different bases likely (odd-lot scope, float
inclusion) but unresolved — **primary NEPSE daywise summary still
required** for "authenticated activity and turnover" as specified.

## New finding — srijan 2016-09-03 date-label defect

`srijan_nepse_data/daily/2016/2016-09-03.csv` is **mislabeled
2016-09-04 data**: all 141 symbols common to the file and the
2016-09-04 floorsheet match contract volume **exactly (141/141)**;
only 2/132 match the 2016-09-05 floorsheet. This explains both the
missing srijan 09-04 file and the previously reported "Saturday
duplicate" anomaly. Chukul labels the same session correctly as
2016-09-04 (e.g. ADBL O991 vs srijan's O998, identical H/L/C/V).

**Effect on 2016-09-03 disposition**: no genuine Saturday session
evidence exists in local archives — strengthens (does not settle) the
non-session hypothesis; still pending independent review per the
fail-closed rule. Any consumer joining srijan by date must treat
2016-09-03 as 2016-09-04.

## What remains blocked

- Authenticated NEPSE daywise summaries / original contract rows for
  the turnover conflicts — not present in any local lineage.
- Independent review of #511/#516 and the 2016-09-03 exclusion
  proposal — cannot be self-approved.
- SKDBL→SAPDBL symbol-change event registration — upstream lifecycle
  decision (evidence package ready in this doc + JSON).
