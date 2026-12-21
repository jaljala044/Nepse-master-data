# P275 — Lifecycle, Calendar and Corporate-Action Recovery (2026-12-01)

Branch `p275/lifecycle-ca-evidence-20261201` off `research/v301-master-admission` @ `04bed771`.
Review-only evidence work; `admitted_records: 0` throughout. No canonical admission,
no register mutation, no corporate-action adjustment factors applied.

## Task 01 — Preserve completed baseline
`COMPLETED_PREVIOUSLY — SKIPPED`. PR #469 baseline (`evidence/pr469_baseline/`),
KMCDB correction and `verified_exceptional_open` support validated clean at `e5c24d3`
(`valid: true`, 0 errors). No contradictory evidence found; not reopened.

## Task 02 — Remaining lifecycle inventory
Reconciled the 25 `P266-LIFE-*` records in
`evidence/p131_lifecycle_first_trade_sweep_2026-11-30/lifecycle_review_queue.csv`
against `evidence/security_identity_lifecycle_master_2026-11-29.csv`:
18 already resolved in the master register (9 `verified_primary_notice`,
8 `verified_secondary_first_trade_archive_match`, 1 `verified_secondary_notice`);
7 remain `unverified` (GBLBS, GILB, HLBSL, MNBBL, NLO, NMBMF, RBCL).

## Task 03 — P275 lifecycle recovery (floorsheet adjudication)
Scanned **all 9,452 staged floorsheet files** across 11 sources for first-appearance
dates of all 25 symbols (`/tmp/fs_first_seen.json` → ledger below).

Ledger: `evidence/p275_lifecycle_floorsheet_adjudication_2026-12-01.csv`

| Disposition | Count | Symbols |
|---|---|---|
| CONSISTENT (floorsheet first-seen = verified start) | 13 | API, BARUN, GRDBL, HIDCL, JSLBB, MATRI, MERO, NGPL, NMFBS, PRIN, RSDC, SWMF, VLBS |
| PREDECESSOR_LINEAGE_DOCUMENTED | 5 | GBBL, NMB, PRVU, SBL, SHINE (floorsheet rows from 2014-05-05 coverage start predate current-entity `valid_from`; reused tickers — Task 07 guard) |
| CONFLICT_DOCUMENTED | 2 | GBLBS, GILB (same-lineage OHLCV bars ~2015 vs floorsheet first 2018; possible P139-style floorsheet omission in microfinance cohort) |
| REMAINS_UNVERIFIED | 4 | HLBSL (P139 omission boundary 2023-07-23), MNBBL (first-seen = coverage start), NLO (predates all archives), NMBMF (OHLCV-vs-floorsheet conflict) |
| **PROPOSED_PROMOTION** | 1 | **RBCL → `verified_secondary_first_trade_archive_match`**: first floorsheet transaction 2015-06-22 on a `verified_open` session after 13.5 months of prior coverage with zero RBCL rows; project OHLCV first bar independently agrees (2015-06-22). Two independent evidences, same semantics as existing archive-match tier. |

Note: kaggle/rajeevpaudel/nepse_historical floorsheets are ONE CSV lineage —
their agreement is not independent corroboration. hf/chukul_floorsheet/monthly
sources start ≥2023 and cannot reach the 2014–2018 first-seen dates.

## Task 04 — Ambiguous calendar dates
`COMPLETED_PREVIOUSLY — RESOLVED IN MASTER DATA`. All 14 dates held as
`project_accepted_open` by scanner-pro P4.11.19 are already `verified_open`
in `calendar/trading_calendar.csv` via `NEPSE_INDEX_HF_UREKMAZINO69`
(exchange-published sector-index fixings, hf_indices archive).
Ledger: `evidence/p275_ambiguous_calendar_reconciliation_2026-12-01.csv`.

**Correction to upstream adjudication**: 2021-03-07 (Sunday) is a **genuine
make-up session**, not an aabishkar2 label-shift artifact. Two floorsheet
lineages contain 23,500 (kaggle) / 53,911 (rajeevpaudel) real transactions
across 78 symbols dated 2021-03-07; no 2021-03-08 file exists anywhere.
Scanner-pro's "aabishkar2 03-07 row = Monday 03-08 data" conclusion is
superseded — the upstream calendar should be corrected to `verified_open`
(floorsheet-backed) rather than `project_accepted_open`.

## Task 05 — NLO suspension investigation
**RESOLVED — NOT SUSPENDED.** Official NEPSE API (`/api/nots/security/198`):
`permittedToTrade=Y`, `activeStatus=A`, last update 2026-09-30. Official
company-news feed: 22 NLO filings 2019→2026, zero suspension/halt notices.
Zero trades since 2026-09-30 is extreme illiquidity (~NPR 28Cr company,
sporadic trades weeks–months apart per secondary sources) plus the 15%
bonus ex-date adjustment ~2026-09-18. Documented:
`evidence/p275_nlo_status_investigation_2026-12-01.json` +
`evidence/captures/nlo_status_2026-12-01/` (raw API captures, SHA256).

## Task 06 — Corporate-action evidence
Matched all 80 `candidate_unverified` suspects in
`evidence/corporate_action_suspect_register_2026-11-29.csv` against the
**official NEPSE company-news feed** (9,217 items captured to
`data/staging/official_news_2026-12-01/company_news_all.json`).

Ledger: `evidence/p275_ca_official_news_reconciliation_2026-12-01.csv`

| Verdict | Count |
|---|---|
| OFFICIAL_NEWS_CORROBORATED (≤40d) | 62 |
| OFFICIAL_NEWS_NEARBY_REVIEW (41–75d) | 2 |
| NO_OFFICIAL_NEWS_IN_FEED_WINDOW | 16 |

The 16 uncovered are all 2020-01→2021-05 events — before per-symbol news
coverage begins (~late 2021). Zeuton CA clauses exist for all 16 but carry
BS-year labels that must not be Gregorian-converted (existing convention).
Extracted bonus %/right ratios/book-close dates are recorded per row;
no adjustment factors applied.

## Task 07 — Identity conflict prevention
Floorsheet scan confirms the documented predecessor-ticker pattern for
GBBL/NMB/PRVU/SBL/SHINE: transaction rows exist from the 2014-05-05
floorsheet coverage boundary while current-entity `valid_from` is
2015–2017. Any historical join must bound by `lifecycle_valid_from`;
pre-boundary floorsheet rows belong to predecessor instruments.
SAPDBL/SKDBL conflicts untouched (owned elsewhere). No register mutation.

## Task 08 — Evidence packaging
All ledgers carry source paths, verdicts, confidence (verdict tiers),
conflicts and review requirements. Official evidence (NEPSE API captures,
SHA256-addressed) is separated from same-upstream mirrors (CSV floorsheet
lineage counted once) in the lifecycle ledger notes.

## Task 09 — Regression and integration
`test_p275_recovery_ledgers.py` — deterministic schema/invariant tests for
the three new ledgers (row counts, required fields, verdict vocabularies,
RBCL promotion preconditions). Separate branch + draft PR; Agent-1 P269 and
Agents 3/4 concurrent work untouched (no shared files modified).

## Task 10 — Continuous recovery
Executed follow-ups:

1. **Microfinance floorsheet-omission extended (P139 generalization)**.
   Zeuton OHLCV bars for the conflicting cohort show *real* trading —
   consecutive verified-session bars with varying OHLC and positive volume
   (GBLBS ramp 2015-11-25→12-02, GILB 2015-12-22+, NMBMF IPO ramp
   337→580 over 2015-12-23→31, HLBSL 2015-11-26+). Since the OHLCV lineage
   is the NEPSE history API and the bars are geometrically valid, the CSV
   floorsheet lineage demonstrably omitted these laghubitta/microfinance
   symbols before ~2018 — the P139 defect is **not HLBSL-specific**.
   Consequence: floorsheet-absence cannot disprove trading for this cohort;
   GBLBS/GILB/NMBMF stay `unverified` pending an independent tape source
   (none exists locally for 2015–2018).
2. **RBCL corroboration strengthened**: zeuton bar 2015-06-22
   (O=5100 H=5202 C=5202 V=11) exactly matches the floorsheet transaction
   (11 @ 5202.0) — OHLCV and transaction tape agree on price, qty, date.
3. **MNBBL**: zeuton bars from 2011-11-03 (below project period) —
   consistent with floorsheet presence from the 2014-05-05 coverage start;
   first trade predates all archives → stays `unverified`.
4. **CA feed-coverage gap confirmed**: NEPSE `application/dividend|agm`
   endpoints 404 via authenticated client; the 16 pre-2021 suspects have no
   reachable dated official source locally. Zeuton BS-year clauses remain
   the only secondary evidence (unconverted per convention).

Remaining unowned gaps (genuine source-access blockers):
- 6 unverified lifecycle rows need pre-2014 floorsheets or NEPSE listing
  notices (API retention ceiling).
- 16 CA suspects predate the official news feed; need NEPSE archived
  notices or SEBON filings.
- Upstream correction candidate: scanner-pro calendar 2021-03-07 →
  `verified_open` (floorsheet-backed); aabishkar2 label-shift finding for
  that date superseded.
