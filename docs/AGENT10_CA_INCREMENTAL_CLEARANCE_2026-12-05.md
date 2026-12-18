# Agent 10 — Incremental CA clearance @ Agent 4 `eaefd03a` (2026-12-05)

Upstream consumed: Agent 4 `agent4/local-ocr-evidence-recovery` @
`eaefd03a` (successor of `e76bf088` consumed at `caf43aae`). New inputs:
final app-CA extraction (2,848 candidates / 701 unique payloads),
OCR reconciliation, date-review queue refresh, NIMB acquirer-direction
case note, downstream delivery manifest. No OCR duplicated — committed
OCR text and hash-verified payloads only.

## Clearance delta (901 events / 667 restricted records)

| Tier | Events (was) | Records (was) |
|---|---|---|
| VERIFIED_DISTRIBUTION_EVENT | 155 (86) | **155** (86) |
| PARTIALLY_CORROBORATED_EVENT | 669 (333 rec) | 464 (333) |
| PENDING_OCR_EVENT | 0 (200 rec) | **0** — OCR batch complete |
| ZERO_DISTRIBUTION_EVENT | 77 (48 rec) | 77 (48) |

PENDING_OCR eliminated: every referenced notice payload is now fetched,
sha256-verified and OCR'd. VERIFIED records 86 → **155**; all remain
`NOT_ADMISSION_CANDIDATE` — factual verification only.

## Certification register (T01 rerun)

- 155 records, all single application_id, identity verified.
- Approval language present: 98; book-close mentions: 7; effective-date
  mentions: **0** — no effective CA date is established by held evidence.
- Field units: cashDividend 160 percent-verified / 139 unverified;
  bonusShare 142 / 107. Discrepancy register: 547 HIGH-priority rows,
  all QUARANTINED.
- Zero audit unchanged: 70 zero-tier events, all
  `NO_DISTRIBUTION_FIELDS_DECLARED`, **0 verified zeros**.

## Merger status (T04/T11)

- **NIMB**: acquirer direction now verified — NIBL (company no.5)
  absorbs Mega Bank Nepal (company no.1229), NRB approval doc 57555 p3.
  Ratio `१:०.१०` direction within the pair remains unresolved pending
  the merger scheme document (not held). Status stays
  **SINGLE_SOURCE_UNVERIFIED** — do NOT use for adjustment factors.
- **KLBSL/Jalpa doc 66007**: NEEDS_IMAGE_REVIEW — dual-engine OCR fails
  on all dates (scan degradation). Sister doc 64670 verified (MOU
  BS 2080/04/09, letter 2080/04/10). MATRI/KLBSL identity mismatch
  carried to Agent 1 unchanged.
- **GMFIL**: UNRESOLVED_PENDING_PAGE_REVIEW — revised bonus
  रु.६,१७,७६,००० ≈6.5% of ~950.4M paid-up consistent with app 6.5;
  proposal ~70% vs app 7.0 ambiguity persists.

## Handoffs

- **A1/A3**: `agent10_ca_clearance_2026-12-03.{json,csv}` (155 verified
  records with per-event unit-verified facts) +
  `agent10_ca_certification_register_2026-12-03.{json,csv}`.
- **A4**: OCR complete for held corpus; remaining gaps are
  scheme-document-level (NIMB ratio direction, KLBSL 66007 image,
  merger ratios genuinely absent from MOU/approval notices).
- **A8**: nothing admissible — `admitted_records=0`.
- **A11**: `agent10_ca_certification_closure_2026-12-03.json` + manifest.

Frozen baseline preserved: 667 records / 901 events; PR #77/L5
untouched; no inferred clearance, merges, or production activation.
