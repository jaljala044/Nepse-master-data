# Agent 10 — CA Certification Closure (2026-12-03)

Branch `agent10/ca-factual-clearance` (PR #89, on `bab4c5bf`).
Upstream consumed: **Agent 4 @`e76bf088`** — app-CA OCR index grew
211→256 documents (255 done); new deliveries: `app_ca_candidates`
(2,080 candidates / 509 docs), `ca_unit_registry_v1`,
`date_context_resolution` (89 flagged → 25 AD / 3 BS / 61
unresolved), `agent10_date_review_queue`, `ratio_review_notes`,
`agent10_review_pages` (6 page images, all sha256-verified vs
Agent 4 manifest), updated case notes (NIBL acquirer direction
verified via doc 57555).

## T01 — certification of verified records: 86 (was 27)

`agent10_ca_certification_register_2026-12-03.csv` — one row per
record whose best event tier is VERIFIED_DISTRIBUTION_EVENT:

- 86/86 single application_id (no intra-record superseded
  conflicts), 86/86 instrument identity verified, all units
  resolved to `percent` (no x100-ambiguous survivors)
- approval_status `DECLARED_UNATTESTED` on every row; 64 notices
  contain AGM/board approval language (evidence only, not
  attestation); 7 mention book-close; **0 mention effective dates**
- every row: `adjustment_eligibility=NOT_ELIGIBLE_PENDING_OWNER_APPROVAL`,
  `admission_eligibility=NOT_ADMISSION_CANDIDATE` — factual
  verification is strictly separated from admission.

## T02 — incremental clearance

Agent 4's new OCR batch moved records: **VERIFIED 27→86,
PARTIAL 148→333, PENDING 437→200, ZERO 55→48** (events:
VERIFIED 86, PARTIAL 454, PENDING 284, ZERO 77). Prior
adjudication preserved in git history; clearance JSON regenerated
deterministically from the same stamp.

## T03 — discrepancy register (148→333 partial records)

`agent10_ca_discrepancy_register_2026-12-03.csv` — 396 field-level
rows: cashDividend 101, bonusShare 75, event-level 220. **All 396
are HIGH price-adjustment priority** (every partial record carries
nonzero declared amounts). All dispositions
`QUARANTINED_FIELD_UNVERIFIED` / `QUARANTINED_EVENT_PARTIAL`.
Unresolved fields never enter adjustment factors.

## T04 — merger verification

- **NIMB/MEGA**: NRB letter 56523 condition (२) states swap ratio
  `१:०.१०` in entity order "नइब र मेगा" (NIBL first). Acquirer =
  NIBL independently verified (doc 57555). Direction of 1:0.10
  (whether 1 NIBL→0.10 MEGA-value or per-MEGA-share NIMB
  entitlement) and scheme terms remain unresolved — ratio stays
  **SINGLE_SOURCE_UNVERIFIED**, barred from adjustment factors.
- **KLBSL doc 66007**: dual-engine OCR failure confirmed —
  tesseract AND Apple Vision (fresh targeted re-OCR of the
  Agent-4-rendered page, sha256 `164aa20d…`) both return
  illegible dates (`2050/93/95`, `2050/0X/9R`). Scan degradation,
  not extraction failure → **NEEDS_IMAGE_REVIEW** (human).
  Sister doc 64670 verified clean: MOU signed BS 2080/04/09
  5:00pm, letter BS 2080/04/10.
- **MATRI/KLBSL**: identity mismatch confirmed (KLBSL docs filed
  under MATRI symbol); Agent 1 owns instrument reconciliation —
  no CA may be assigned to MATRI from these docs.
- **GMFIL**: arithmetic cross-check on notice OCR narrows but
  does not resolve: revised bonus रु.६,१७,७६,००० ≈ 6.5% of
  ~950.4M paid-up (consistent with app 6.5 direct-percent);
  proposal ~70% vs app 7.0 ambiguity persists. Remains
  UNRESOLVED_PENDING_PAGE_REVIEW.

## T05 — zero-distribution audit

All **70** zero-tier events carry `amounts: {}` — **zero
NO_DISTRIBUTION_FIELDS_DECLARED, zero explicit zeros, zero
verified zeros**. Missing source values can never become a
verified zero; those records stay restricted.

## T06 — adjustment-factor safety

`tools/agent10_adjustment_safety.py` + 11 tests: rejects
unit-unverified, missing effective date, duplicate
security_id+ex_date, superseded/conflicting notices,
DECLARED_UNATTESTED approval, look-ahead bias, factor/unit
mismatch (x100 class), reversed merger direction. No adjusted
prices published from unresolved events.

## T07 — handoff

Artifacts: certification register (86), discrepancy register
(396), zero review (70), clearance JSON/CSV, closure summary,
manifest (sha256-bound), this doc. Consumers: Agent 1
(certification candidates), Agent 3 (safety-gate contract +
discrepancy priorities), Agent 8 (controlled admission
assessment — nothing admissible), Agent 11 (independent
qualification). `admitted_records=0`; PR #77/L5 frozen; no
merges, no production activation, $0 spend.
