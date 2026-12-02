# P171 — Historical Identity Integration & Final Certification

Branch `agent3/p171-identity-integration`, stacked on P170
(`ca3ea601`). All outputs review-only: `admitted_records=0`.
"S21–S25" had no literal referent in repo/registers/PRs (same as
prior S-series) — handled as generic hardening requirements.

## T01 — Resolver hardening

`p170_identity_certification.certified_resolve` now validates real
calendar dates (`date.fromisoformat`), not just shape — `2018-13-40`
→ BLOCKED. P170 classification artifacts consumed via P171 indexes.
Current status never overrides historical evidence: lifecycle
candidate states drive decisions; `VERIFIED_ELIGIBLE` requires
verified lifecycle evidence (0 rows qualify).

## T02 — Row-level reconstruction integration
(`p171_row_level_scan_2026-12-02.json`)

All **577,042** Agent-7 PR #50 records (head `b177fafb`, latest
generation) scanned row-by-row:

| Outcome | Rows |
|---|---|
| EFFECTIVE_DATE_UNKNOWN | 402,069 |
| DELISTED_CANDIDATE | 62,517 |
| NON_EQUITY_DELISTED_CANDIDATE | 20,666 |
| NON_EQUITY_EFFECTIVE_DATE_UNKNOWN | 57,657 |
| UNCOVERED_IDENTITY | 26,455 |
| SUSPENDED_CANDIDATE | 3,117 |
| PRE_LISTING | 4,561 |
| VERIFIED_ELIGIBLE | **0** |

**G5 reassessment:** baseline 180,066 violations → **153,611 rows
identity-resolved** at symbol level, **26,455 rows still uncovered**
(64 symbols). Exact accounting: 153,611 + 26,455 = 180,066.
Non-equity rows separated: **78,323** — cannot enter ordinary-equity
scanner rankings.

## T03 — Instrument eligibility

All 952 P170 classifications applied per-row; debentures (90) and
mutual funds (74) flagged `NON_EQUITY_*`; promoter/preference shares
remain equity-family but distinct classes for consumers.

## T04 — Unresolved register
(`p171_unresolved_symbol_register_2026-12-02.json`)

65 symbols: **21 predecessor_instrument_agent4**, **42
genuinely_unknown_security**, **2 malformed_symbol** (quarantined).
No IDs invented; Agent-4 spec already issued (P170).

## T05 — Lifecycle dependencies
(`p171_lifecycle_dependencies_2026-12-02.json`)

Priority matrix for quarantine recovery (2026-06-26 cohort),
Agent-1 P315 recovery, Agent-7 G5 eligibility, Agent-8 200-session
warmup — all BLOCKED on verified effective dates / Agent-4 evidence /
independent review respectively.

## T06 — Document recovery

- 4 JPGs OCR'd via new `tools/cdsc_image_ocr.swift` (Vision on
  CGImage): `p171_jpg_ocr/` — 1 procurement EOI (not lifecycle),
  2 near-unreadable scans, 1 Devanagari letter with unreliable
  dates. **0 confirmed lifecycle events.**
- 2 "malformed PDFs" are literally ASCII `Unable to load file`
  server-error bodies — source exhausted, documented; evidence
  stays restricted.

## T07 — Frozen review manifest
(`p171_frozen_review_manifest_2026-12-02.json`)

148 packages frozen with per-request record keys, proposed hashes,
source hashes, effective dates, restrictions, evidence limitations;
artifact SHA-256s for all 4 request files; producer/consumer commit
pins. No signatures.

## T08 — Consumer tests
(`p171_consumer_tests_2026-12-02.json`)

5/5 PASS: invalid calendar date → BLOCKED; NIMB pre-boundary →
BLOCKED; non-equity flagged; identity-only resolution never
VERIFIED; missing lifecycle dates never VERIFIED.

## Tests

10 new P171 tests; full discovery in CI.
