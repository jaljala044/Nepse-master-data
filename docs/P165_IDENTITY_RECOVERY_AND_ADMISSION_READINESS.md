# P165 — Security Identity Recovery & Admission Readiness

Date: 2026-12-01 · Branch: `agent3/p165-identity-recovery` (stacked on
P164 `dec0762b`, draft PR, unmerged) · Agent 3 · `admitted_records=0`

Baseline: P164 PR #38 head `dec0762b`. Dedup gate: P158/P162/P164 not
repeated; Agent-4 (corporate actions), Agent-1 (OHLCV), Agent-6 (new
sources) untouched.

## What was recovered

### T01/T02 — Recovered facts + calendar conversion

`tools/p165_identity_recovery.py` converts P164 DIRECT findings into
staged candidates. **No pre-existing BS→AD converter was found in any
repo** — `nepali-datetime==1.0.8.5` (deterministic calendar-table
data, not estimation) was introduced, range-gated, and anchor-validated
(`2000-01-01 BS → 1943-04-14 AD`). Every conversion records library
version + anchor status; `verified=true` only when an independent AD
date corroborates.

| Symbol | Event (kept separate) | BS verbatim | AD | Verified |
|---|---|---|---|---|
| ALICL | `listing_on_nepse` | 2067/01/03 | 2010-04-16 | **yes** — matches NEPSE `listingDate` and `tradingStartDate` |
| ALICL | `share_trading_commencement` | 2067/01/29 | 2010-05-12 | **no** — NEPSE shows 2010-04-16 for both fields; genuine discrepancy preserved, not resolved |
| HBL | `successor_share_listing` (erstwhile Civil Bank Ltd.) | 2079/11/25 | 2023-03-09 | no independent AD corroboration; kept distinct from HBL's own `listingDate` 1988-07-04 / `tradingStartDate` 2007-07-25 |

The ALICL discrepancy is meaningful: the filing distinguishes listing
(2067/01/03) from trading start (2067/01/29), while NEPSE's
`tradingStartDate` equals the *listing* date — the field semantics are
not interchangeable and are flagged for reviewer adjudication.

### T03 — Unresolved listing dates (BPCL, CBBL, MNBBL, SADBL)

P164 proved the filing corpus contains only listed-status boilerplate.
New evidence used: the **pinned NEPSE security-classification capture**
(`pr469_baseline`, SHA256-indexed, upstream commit `39780efc`) — an
authenticated API copy carrying `listingDate` + `tradingStartDate`:

- BPCL: listing 2004-12-28 / trading 2007-07-26
- CBBL: listing 2004-12-28 / trading 2007-07-26
- MNBBL: listing = trading 2015-09-22
- SADBL: listing = trading 2017-07-26

All staged as `candidate_requires_dedicated_circular`. **Residual
blocker:** dedicated NEPSE listing circulars remain unfound — the
`nepalstock.com` notice endpoint is `BLOCKED_AUTH` (OAuth user session,
Agent-4 P153) and CDSC depth is `SHALLOW_OPERATIONAL_ONLY`. Corpus
searches are exhausted; no further automated path exists without
authorized NEPSE credentials.

### T04 — ISIN recovery (27 symbols)

All 27 P164-unresolved symbols already carry ISINs in the security
master, and **all 281 master ISINs pass ISO 6166 format + Luhn check
digit** (algorithm validated against US0378331005/GB00B03MLX29). Every
symbol's master ISIN is byte-identical to the NEPSE classification
capture value. Provenance: pinned classification capture
(`sha256 1b265854…`, commit `39780efc`). **No ISIN effective/assignment
date exists in any source** — recorded as `not_present_in_sources`;
historical identity continuity remains unproven. No ISIN was invented
or derived.

### T05 — Unreadable document recovery (OHL ×2, EDBL ×1)

Ran the repo's own macOS Vision OCR (`tools/cdsc_pdf_ocr.swift`) at
200 and 300 dpi on the original hash-verified payloads (untouched).
Output remained encoding-garbled (scanned Nepali-language interim
financial statements); **no ISIN or listing fact could be verified
against source pages** → all three stay `UNREADABLE_OR_INCOMPLETE`.
Blocker: requires human-grade OCR or authenticated replacement
documents.

### T06 — Staged corrections

`evidence/p165_staged_identity_corrections_2026-12-01.json` — proposed
rows in the **existing** `security_identity_lifecycle_master` schema
(13 fields, unchanged): 27 ISIN evidence bindings + 4 listing-date
candidates + ALICL event candidates, all marked
`lifecycle_evidence_status=staged_candidate_unverified` with evidence
URIs. Canonical master CSV untouched.

### T07 — Record-level admission requests

`evidence/p165_admission_requests_2026-12-01.json` — 30 requests (3
events + 27 ISIN bindings), each binding record key, proposed values
(BS verbatim + AD + conversion provenance), original evidence
(reference ID, document SHA-256, page, excerpt), event semantics,
methodology version `p165.v1`, and a recomputed `evidence_sha256`.
`verify_request_integrity()` fails closed on missing provenance,
hash mismatch, or invalid ISIN check digit. **All requests are
PENDING_INDEPENDENT_REVIEW — no self-approval.**

### T08 — Release readiness

`evidence/p165_release_readiness_2026-12-01.json` — 30/30 requests
eligible for independent review; unresolved identities scoped to
affected securities only (OHLCV/floorsheet/calendar datasets
unaffected). Agent-2 note included: consume nothing until human
approval artifacts exist; ALICL listing vs commencement and HBL
successor-share semantics must not be conflated.

## Tests (T09)

`tests/test_p165_identity_recovery.py` — 13 tests: ISIN check digit
(valid/invalid/malformed), BS→AD known conversions + anchor +
fail-closed invalid dates, listing-vs-commencement separation, ISIN
conflict detection, no invented effective dates, request integrity +
tamper/provenance/check-digit failures, merger-successor semantics,
canonical-master non-modification. Full discovery: **626 tests OK**.

## Artifacts

`evidence/p165_recovered_identity_facts_2026-12-01.json`,
`p165_isin_validation_2026-12-01.json`, `p165_ocr_recovery_2026-12-01.json`,
`p165_staged_identity_corrections_2026-12-01.json`,
`p165_admission_requests_2026-12-01.json`,
`p165_release_readiness_2026-12-01.json` (+ canonical un-suffixed
copies). New runtime dep: `nepali-datetime==1.0.8.5` (added to CI).

## Remaining blockers

1. ALICL trading-commencement AD date conflicts with NEPSE
   `tradingStartDate` (2010-05-12 vs 2010-04-16) — needs human
   adjudication of field semantics.
2. Dedicated listing circulars for BPCL/CBBL/MNBBL/SADBL — blocked on
   NEPSE OAuth credentials.
3. ISIN assignment effective dates — absent from all captured sources.
4. 3 garbled PDFs — need human-grade OCR or replacement docs.
5. All 30 requests await independent human review; nothing admitted.
