# P170 — Historical Identity Certification

Branch `agent3/p170-identity-certification`, stacked on P169
(`5dd83d47`). All outputs review-only: `admitted_records=0`.

## T01 — Hardened resolver (`p170_hardened_resolver_2026-12-02.json`)

`tools/p170_identity_certification.py::certified_resolve` emits eight
distinct decisions: `IDENTITY_RESOLVED`,
`HISTORICAL_ELIGIBILITY_VERIFIED`, `EFFECTIVE_DATE_UNKNOWN`,
`SUSPENDED`, `DELISTED`, `PRE_LISTING`, `AMBIGUOUS`, `BLOCKED`.
Identity resolution alone never authorizes a price observation — only
`HISTORICAL_ELIGIBILITY_VERIFIED` does, and only with verified
effective dates (none exist yet → 0 verified in sample). Sample of
107 cases: BLOCKED 26 (all 24 missing/predecessor identities +
malformed), EFFECTIVE_DATE_UNKNOWN 51, IDENTITY_RESOLVED 22 (no
date supplied), SUSPENDED 8, VERIFIED 0 — honest fail-closed result.

## T02 — Notice OCR (`p170_notice_ocr_extraction_2026-12-02.json`)

22 of 24 non-clean PDFs processed with macOS Vision OCR @300 dpi
(`tools/cdsc_pdf_ocr.swift`, en-US only — `ne-NP`/`hi-IN` unavailable
on host). Original bytes + per-page SHA-256 preserved under
`evidence/p170_notice_ocr/`. 2 PDFs unopenable by Quartz
(`notice_1104`, `notice_1105` — malformed); 4 JPGs out of scope for
the PDF renderer. **0 confirmed lifecycle events**; 10 keyword hits
recorded as unverified candidates. Notable: `notice_1109` OCR shows
Devanagari-mangled text referencing merger/acquisition near "WOM"
tokens — consistent with the WOMI predecessor case; routed to
Agent-4 context, not promoted.

## T03 — Agent-4 predecessor dependencies
(`p170_agent4_predecessor_dependencies_2026-12-02.json`)

21 floorsheet-traded predecessor candidates converted into an exact
dependency spec: predecessor security_id, ISIN, validity interval,
linking corporate action + effective date, successor cross-check.
Blocks Agent-1 OHLCV pairs pre-cutover. Agent 3 does not acquire
corporate-action evidence.

## T04 — Final classification
(`p170_instrument_classification_2026-12-02.json`)

All 25 remaining unclassified resolved via NEPSE `securityName`
(authoritative issuer metadata; two names contain misspellings —
"Promoer"/"Prmoter" — flagged `security_name_misspelled`, never
suffix-inferred). Final: ordinary_equity 490, promoter_share 290,
debenture 90, mutual_fund 74, preference_share 8,
**unclassified 0**.

## T05 — Agent-7 G5 reassessment
(`p170_g5_reassessment_2026-12-02.json`)

Agent-7 PR #50 gate (`t07_eligibility_gate.py`) reported 180,066 G5
violations against a 281-symbol identity master. Recomputed against
the reconstructed corpus (801 unique symbols across
`p311_chronology_ohlcv` + `t05_incremental_ohlcv`): **736 symbols
now identity-covered** (incl. non-equity classes separated),
**65 still uncovered** — mostly predecessor/malformed identities
awaiting Agent-4 evidence. Row-level violation reduction requires
Agent-7 gate rerun on a merged branch; coverage is identity-level
only and does not confer price eligibility.

## T06 — Consolidated review packages
(`p170_consolidated_review_packages_2026-12-02.json`)

30 P165 + 118 P168 + 118 P169 (same records rebuilt) → **148 unique
requests**, 118 duplicates collapsed by `request_id`. Every package
carries record key, proposed hash, source hashes, effective dates,
restrictions; all `PENDING_INDEPENDENT_REVIEW`. No signatures.

## T07 — Agent-8 engine integration
(`p170_agent8_integration_2026-12-02.json`)

Ran Agent-8's actual `canonical_release.verify_identity_approvals`
(`origin/agent8/canonical-release`) in a temp root against this
branch's packages and verifier modules:
- unsigned requests, no keyring → `BLOCKED_APPROVAL` (148 checked)
- forged unsigned approval artifact → `BLOCKED_APPROVAL`
- altered request binding → `BLOCKED_APPROVAL`
Snapshot-only references cannot become historical records; the
engine delegates to `p166_admission_integration.verify_identity_approval`
with an empty operator keyring → fail-closed.

## T08 — Consumer compatibility

Resolver states are consumable by Agents 1/2/5/6/7/8 via
`certified_resolve`; Agent-7 export expanded implicitly (736 covered
symbols); Agent-6 gets final classes incl. promoter_share for sector
mapping; Agent-8 consumes requests through the P166 contract only.

## Tests

`tests/test_p170_identity_certification.py` — 11 tests: resolver
states, NIMB boundary, malformed dates, zero-unclassified, package
dedupe, Agent-8 rejection cases, G5 improvement, OCR honesty.
Full discovery: see CI.
