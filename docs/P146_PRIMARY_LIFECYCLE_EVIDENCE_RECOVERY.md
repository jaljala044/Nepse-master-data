# P146 — Primary Lifecycle Evidence Recovery

**Status:** evidence-closure pass; `admitted_records=0` throughout. No lifecycle
date was created, inferred, or modified. No record was promoted.

**Inputs (all committed, SHA-256 in `evidence/p146_source_manifest_2026-12-01.json`):**
- `evidence/p145_lifecycle_cohort_reconciliation_2026-12-01.json` — authoritative 62/77 split
- `evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv`
- `evidence/pr469_baseline/nepse_security_classification_parsed-classification.json` — 281-row NEPSE snapshot (2026-11-28 capture)
- `evidence/p144_identity_boundary_reconciliation_2026-12-01.json` — 8 identity-boundary cases

Tool: `tools/p146_primary_evidence_matrix.py` (deterministic, rerunnable).

## 1. Machine-readable outputs

| Artifact | Path |
|---|---|
| Per-symbol matrix (77 rows) | `evidence/p146_primary_evidence_matrix_2026-12-01.json` |
| Prioritized request queue | `evidence/p146_primary_evidence_request_matrix_2026-12-01.csv` |
| Source/output hash manifest | `evidence/p146_source_manifest_2026-12-01.json` |

## 2. Readiness status distribution (77 symbols)

| Status | Count | Meaning |
|---|---|---|
| VERIFIED_PRIMARY | 0 | Would require official classification trading-start **and** an independent-lineage executed-trade observation on that exact date — none satisfy both |
| PARTIAL_PRIMARY | 50 | Official classification row exists (security id, ISIN, listingDate, tradingStartDate) but contemporaneous executed-trade primary evidence is absent |
| SECONDARY_ONLY | 0 | — |
| COVERAGE_GAP | 27 | `PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE`: exchange start predates archive coverage; unresolvable from current inputs |
| NO_EVIDENCE | 0 | — |

The 36-case pre-archive cohort from P145 counts all unverified symbols including
9 scanner-verified ones; within the 77-symbol unverified set the binding
coverage-gap subset is **27**. The other 9 pre-archive symbols (AHPC, FMDBL,
KMCDB, NBL, NLG, SHPC, SINDU, SKBBL, SLBBL) sit outside the unverified set and
are not in this matrix.

## 3. Eight identity-boundary cases

CZBIL, GBIME, JBBL, KBL, MNBBL, PCBL, SADBL, SANIMA — all `PARTIAL_PRIMARY`.

- Each has a classification row (security id + ISIN + listingDate +
  tradingStartDate) and P144 Chukul continuity evidence (`chukul_sha256`
  recorded per case).
- **ISIN/security-id continuity across periods is NOT proven**: the snapshot is
  a single point-in-time capture; there is no historical ISIN change log in the
  captured API surface. `isin_change_evidence = NOT_AVAILABLE_SINGLE_SNAPSHOT`.
- `listingDate == tradingStartDate` equality and `capitalGainBaseDate` are
  recorded as corroboration only — explicitly not standalone proof of
  historical identity. No date was changed on this basis.
- Required to resolve: corporate-action/continuity record bridging
  listingDate→tradingStartDate; contemporaneous classification snapshot;
  ISIN change history.

## 4. Pre-archive (COVERAGE_GAP, 27) and NABIL/NICL

- All 27 carry tier `PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE`. Per P145, Chukul
  continuity cannot be inferred for exchange starts predating archive coverage;
  the matrix encodes "Do NOT infer continuity from post-start Chukul bars" in
  every row's required-evidence list.
- **NABIL / NICL** flagged `sparse_or_relisted_review`: classification
  listingDate (1985-11-24 / analogous) precedes archive-era tradingStartDate
  (2007-07-25 / 2007-07-29) by >20 years — consistent with re-listing or
  restructuring. Missing periods are **not** interpolated; both remain
  COVERAGE_GAP pending pre-2012 NEPSE daily-bulletin/floorsheet archives.
- 37 symbols total flagged `sparse_or_relisted_review` (listing/trading-start
  year mismatch) — all bank/financial-era listings whose archive coverage is
  incomplete.

## 5. Source availability findings

Live NEPSE API (`nepalstock.com.np`) is unreachable from the build environment
(curl 000 — geo/network block); captures require the Docker-capable CI runner
or a credentialed host. No historical (pre-2012) classification endpoint, no
first-executed-trade ledger, and no ISIN change-history endpoint are known in
the captured API surface. These are recorded in the manifest under
`unavailable_primary_sources` — they are external evidence blockers, not code
gaps.

## 6. Regression tests

`test_p146_evidence_matrix.py` — **17 tests, all pass**:

- Committed-matrix invariants: `admitted_records=0` on all rows, status enum +
  counts, 62/15 cohort split with empty intersection, no duplicate symbols, no
  date-inference fields, identity cases flagged, conflicts preserved, coverage
  -gap rows require pre-2012 primary archive, request CSV covers all 77,
  manifest hashes valid.
- Synthetic classifier checks: VERIFIED_PRIMARY requires all criteria;
  COVERAGE_GAP precedence; NO_EVIDENCE/SECONDARY_ONLY paths; conflicting
  effective dates preserved (not resolved); ISIN-change evidence requirement;
  sparse/re-listed flagging.

## 7. Blocker register update & prioritized queue

Top of `evidence/p146_primary_evidence_request_matrix_2026-12-01.csv` (priority 1):
50 PARTIAL_PRIMARY symbols need contemporaneous NEPSE classification snapshots,
trading-commencement circulars and ISIN/security-id records at their
exchange-reported start era. Priority 2: 27 COVERAGE_GAP symbols need pre-2012
NEPSE bulletin/floorsheet archives. All require owner-facilitated source
acquisition or a credentialed capture host — no self-service path exists.

`admitted_records=0` preserved; release gate remains fail-closed.
