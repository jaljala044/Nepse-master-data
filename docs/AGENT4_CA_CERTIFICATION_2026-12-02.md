# Agent-4 CA Certification & Historical Adjustment — T01–T12 (round 2)

Baseline PR #48 @ bb9b97c9 · `admitted_records=0` · no merges/self-approval.

## T01 — Adjustment mathematics: backward-adjusted series
`tools/p_agent4_backward_adjustment.py`: standard backward adjustment —
bars before ex-date multiplied by cumulative event factors; `as_of`
parameter bounds usable events (point-in-time leakage guard); HOLD events
never applied; raw preserved as `*_raw`. 8 tests: bonus/rights/split/
consolidation/multi-event/missing-data/leakage/raw-immutability — all OK.
C06–C08 interpreted as: forward-vs-backward convention conflict (resolved:
backward series for research overlays, raw canonical untouched), as-of
dating (implemented), factor-input validity (engine HOLD gates retained).

## T02 — Unit normalization (C09–C10)
`tools/p_agent4_ca_normalize_reconcile.py` → `p_agent4_ca_events_normalized_2026-12-02.jsonl`:
raw values + `inferred_unit` (PERCENT_CANDIDATE ≤100 / AMBIGUOUS_GT100) +
confidence; stage dates preserved separately (addedDate/expiry/agmDate/
bookCloseDate); book closure NEVER substituted for ex-date.

## T03 — Declaration reconciliation (C11)
`evidence/p_agent4_ca_reconciliation_2026-12-02.json`: 2,039 records →
41 multi-record groups — 12 REPEATED_ANNOUNCEMENT, 29
REVISED_OR_CONFLICTING_PROPOSAL, 1 cancellation mention. All originals
preserved; double-adjustment guard via same-date collision detection.

## T04 — Expanded endpoint coverage
`p_agent4_nepse_app_ca_acquire.py --all-master`: security_master 281
equities (superset of 77 cohort; P170's 490-instrument register not fully
mapped to endpoint ids in this pass). **562/562 fetches HTTP 200**, raw
JSON + sha256 ledger. Yield: 2,039 records, 562 CA-bearing.

## T05 — Predecessor recovery (Agent-3 PR #52 deps)
`evidence/p_agent4_predecessor_ca_dispositions_2026-12-02.json`: all 21
symbols → HOLD_NO_CA_EVIDENCE_IN_ACQUIRED_SOURCES with floorsheet
delisting bounds. Zeuton/OTHER/suspect registers contain zero merger rows
for these symbols; p169 confirmed absence from NEPSE/CDSC acquisitions.
Requires CDSC/SEBON historical merger notices or issuer filings — not yet
acquired. No identities fabricated.

## T06 — Devanagari recovery: BLOCKED
No tesseract/ocrmypdf/easyocr/paddleocr installed; macOS 12.7 Vision lacks
Devanagari (P155-verified). 978 scanned PDFs remain `no_text_layer`;
extractor is resumable if a permitted engine appears. Recorded in
`evidence/p_agent4_blockers_2026-12-02.json`.

## T07 — 291 reassessment
`evidence/p_agent4_price_basis_reassessment_2026-12-02.json`: pending-291
symbols have ZERO overlap with the acquisition cohort → 222
FY-overlap restrictions remain HOLD (no verified ex-dates for those
symbols). New bookCloseDates benefit future cohort work only.

## T08 — NMB: downgraded to INFERRED
`p_agent4_t07_nmb_discrepancy_decision_2026-12-02.json` revised:
scope-exclusion mechanism now `INFERRED_UNTIL_INDEPENDENTLY_SUPPORTED`;
negotiated-trading/broker claims withdrawn; anomalous contracts preserved;
canonical lows 404/789 retained on official-bar authority.

## T09 — June-26 quarantine: NOT LOCATED
P318/Agent-8 blocker register not found on fetched branches; per-security
CA clearance impossible without it. Recorded as blocker.

## T10 — Consumer integration
`evidence/p_agent4_adjustment_consumer_test_2026-12-02.json`: backward
adjustment applied to 565 real verified bars → 208 adjusted, raw columns
preserved, HOLD events skipped. Adjusted series are research overlays
only; canonical raw untouched.

## T11 — Review package
`evidence/p_agent4_independent_review_package_2026-12-02.json` — hashes,
normalized events, disputed items, dates, calculations, restrictions.

## T12 — Counts
- New acquisitions: 408 additional endpoint fetches (562 total, 0 fail)
- Records normalized: 2,039 (562 CA-bearing)
- Consolidated events: 459 bonus / 16 rights / 532 cash / 1,319 AGM
  book-closures; 374 zeuton (symbol,FY) corroborations
- Reconciliation: 41 multi-record groups classified
- Tests: 25 focused OK; full suite pending final run
