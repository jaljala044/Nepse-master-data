# Agent-4 Corporate-Action Acquisition & Price-Basis Certification (T01–T12)

Generated: 2026-12-02 · Branch: `p163/pre-2015-data-quarantine` · `admitted_records=0`

## T01 — Reconciliation (delivered `ac459206`)

PR #35 vs PR #48 conflicts C01–C05 resolved; ISO-week boundary bug fixed; CA
reference rows preserved. See `docs/P35_P48_RECONCILIATION.md`.

## T02 — P158 PDF sweep: COMPLETE

`tools/p_agent4_ca_pdf_extraction.py` processed **all 2,780 valid P158 PDFs**
(resumable, checkpoint `evidence/p_agent4_ca_pdf_extraction.jsonl`):

| Disposition | Count |
|---|---:|
| ok (text layer extracted) | 1,802 |
| no_text_layer (scanned) | 978 |

Keyword triage flagged 762 candidate docs, but inspection shows they are
predominantly **financial-statement line items** ("Bonus Share Issued",
"Cash Dividend Paid" ledger rows, "employment bonus provision") — not
corporate-action announcements. Dividend/AGM notices are largely
**Devanagari-script PDFs** whose embedded fonts produce mojibake under
pypdf (no usable English event text); macOS Vision OCR has no Devanagari
(verified P155) and is never evidence. Net structured yield from the PDF
corpus itself: ~nil for verified events — recorded honestly, not fabricated.

`tools/p_agent4_ca_event_extract.py` ran a strict English-pattern second
pass (`evidence/p_agent4_ca_events_extracted_2026-12-02.jsonl`) capturing
PROPOSED/DECLARED/MENTIONED events with capture_id+sha256 provenance.

## T03–T06 — Corporate-action events

### Primary new evidence (T09 acquisition)

`tools/p_agent4_nepse_app_ca_acquire.py` re-fetched the anonymous NEPSE
application endpoints confirmed in P155 — **154/154 requests HTTP 200**,
raw JSON bytes preserved under
`evidence/captures/p_agent4_nepse_app_ca_2026-12-02/` with per-file SHA-256
and fetch ledger. `tools/p_agent4_nepse_app_ca_normalize.py` produced
`evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl` (794 records).

Structured fields found: `companyNews.dividendsNotice{cashDividend,
bonusShare, rightShare, financialYear}` and `agmNotice{agmDate,
bookCloseDate}` — **official application filings with real book-closure
dates**, exactly the evidence class p248 lacked.

`tools/p_agent4_ca_consolidate.py` →
`evidence/p_agent4_ca_consolidated_events_2026-12-02.json`:

| Event class | Count | Coverage |
|---|---:|---|
| Bonus-share declarations (bonusShare>0) | 213 | FY2076-77 → 2082-83 |
| Rights-issue declarations (rightShare>0) | 3 | ALICL 2079-80, NICL 2080-81, PMLI 2079-80 |
| Cash-dividend declarations (cashDividend>0) | 259 | FY2076-77 → 2082-83 |
| AGM book-closure records (agmDate+bookCloseDate) | 453 | Gregorian dates |
| (symbol,FY) pairs corroborated vs zeuton register | 170 | — |

All records `DECLARED_UNATTESTED`. Units preserved raw — percent-vs-amount
interpretation needs per-security face value before adjustment-factor use.
Zeuton rows remain `UNVERIFIED_SOURCE_ONLY`; the 170 corroborated pairs are
upgrade candidates for independent review, not auto-promotions.

- **T06 mergers/splits/HBL successor**: no merger events exist in these
  endpoints; `OTHER` zeuton rows (34) + 3 curated verified events carried as
  reference only. HBL successor-share dependency remains with Agent-3.

## T07 — NMB discrepancies: RESOLVED

`evidence/p_agent4_t07_nmb_discrepancy_decision_2026-12-02.json`.

Both cases are **OHLC-scope exclusions**, decided on trade-scope evidence —
not majority vote:

- 2015-11-29 contract `201511292849125`: NMB 4,178 @ 274.0 = 1,144,772
  (brokers 49→58). Unique sequential contract no.; qty×rate=amount exact.
- 2016-07-04 contract `201607043554369`: NMB 455 @ 587.0 = 267,085
  (brokers 58→49 — same pair, crossed).

Decisive fact: floorsheet **volume and turnover exactly equal** the official
daily bar (8,963 / 3,104,379 and 21,718 / ~17,094,640), proving genuine
counted transactions — while the NEPSE-published low (404 / 789) excludes
them. These are real contracts outside exchange OHLC scope (negotiated/
busted-print pattern; same broker pair both dates). Canonical daily lows
**404.0 / 789.0 retained**; the contract records remain valid floorsheet
evidence for volume/turnover and are not deleted. Only 2 `low` mismatches
exist repo-wide (p226) — isolated, not systemic.

## T08 — 291 price-basis dependencies: DECIDED (agent4 component)

`tools/p_agent4_price_basis_decisions.py` →
`evidence/p_agent4_price_basis_decisions_2026-12-02.{csv,json}` — **291/291
individual decisions**, binds Agent-6 package sha256 `d82c4621…`.

- All 291 verified bars are `price_basis=raw`; floorsheet candidate legs are
  raw contract-tape values → **same basis, no CA factor required**.
- 69 × `PRICE_BASIS_CONSISTENT_RAW`; 222 ×
  `PRICE_BASIS_CONSISTENT_RAW__CA_FY_WINDOW_OVERLAP_EXDATE_UNVERIFIED`
  (zeuton FY-label rows overlap the trade FY; ex-dates still unverified —
  the new T09 AGM bookCloseDates can now supply them for 77 symbols).
- 0 same-day verified CA boundaries; 0 adjusted verified bars.
- Scope guard honored: resolves `agent4_price_basis` only; Agent-5 dedup and
  Agent-7 chronology holds untouched; nothing promoted.

## T10 — Adjustment-factor engine

`tools/p_agent4_adjustment_engine.py` + 10 tests: validates the 3 curated
events (LBBL BONUS 2025-01-05 ×0.9708737864, DORDI RIGHTS 2025-02-27
×0.5834724541, BNHC RIGHTS 2026-02-16 ×0.5950209046) — all OK decisions;
rejects double-adjustment, future-event leakage, unsupported factors. Raw
and adjusted series kept separate.

## T11 — Producer handoffs

See `docs/AGENT4_PRODUCER_HANDOFFS_2026-12-02.md`.

## T12 — Status

Tests: `test_p_agent4_price_basis_decisions` + `test_p_agent4_adjustment_engine`
17/17 OK (full suite run pending final commit). Commits on
`p163/pre-2015-data-quarantine`; PR #48 updated. No merges, no self-approval.

## Remaining blockers (honest)

- 978 scanned PDFs + Devanagari-mojibake text layers: no machine-readable
  event text; would need Devanagari-capable OCR (external engine) — not
  attempted, recorded as `no_text_layer`/mojibake.
- Zeuton CA register still FY-label-only for pre-2020 events; T09 data
  covers FY2076-82 only. Older ex-dates need CDSC/SEBON/issuer sources.
- cashDividend/bonusShare/rightShare units unnormalized pending
  face-value context.
- T09 covered only the 77-symbol cohort application endpoints; exchange-wide
  CA history (all ~350 symbols) remains uncovered.
