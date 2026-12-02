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

## Round 3 — clearance & integration (baseline 24547cd5)

- **T01 June-26**: fetched A1 P318@673045ad, A8@24ce3587, A7@d2536fd7.
  `p_agent4_june26_ca_clearance.py` → 189 priority-tail decisions:
  150 CA_CLEAR_RAW_COMPARABILITY / 19 EVENT_WINDOW / 14 UNRESOLVED_CONFLICT
  / 6 NO_COVERAGE. Inputs hash-bound (A1 detail sha 7cc259d3…).
- **T02 authenticated engine**: `p_agent4_authenticated_adjustment.py` —
  C16 verified status, C17 verified units, C18 effective date, C19
  sha256+availability<=as_of; as_of future/garbage rejected; strict PIT
  drops trade_date>as_of rows. 22 tests OK.
- **T03 expansion**: P170 490-equity register → 209 remaining (185 D/24 S)
  acquired via --symbols-file: 418/418 HTTP 200 (mostly empty payloads —
  endpoint serves active filings only). Totals: 980 files, 2,168 records,
  608 CA-bearing.
- **T04 conflicts**: 36 revised/conflicting → 30 FINAL_APPROVED_AT_AGM
  (agmNotice amounts match one proposal), 5 NO_AGM_EVIDENCE,
  1 AGM_AMOUNTS_DIFFER, BHPL cancellation unresolved.
- **T05 predecessors**: NEPSE company-news endpoint (9,231 records,
  sha256 66aa54e3…) yielded 40 merger-related records for 11/21
  predecessors; 39 PDFs acquired (sha256 ledger). Ratios still blocked —
  scanned Devanagari/custom-font PDFs.
- **T06 OCR**: BLOCKED — no brew/macports/conda/node; torch OCR has no
  cp315 wheels; kraken needs torch<1.11; tesseract absent; paid APIs
  prohibited. Documented in blockers evidence.
- **T07 fields**: 8,141 CA_BASIS_UNRESOLVED → 6,517
  RAW_COMPARABLE_NO_CA_IN_WINDOW / 1,624 CA_EVENT_WINDOW_UNVERIFIED.
- **T08 consumers**: `p_agent4_consumer_integration.py` — live demo on
  AHL verified bars: authenticated event adjusts 265 rows, unattested
  rejected; contracts emitted for agents 2/3/7/8 with input hashes.
- **T09 review package v2**: 2,168-record inventory + sha256-bound
  artifacts + explicit approval/rejection evidence.

## Round 4 — final CA authentication (baseline 454a760b)

- **T01 C26–C29**: `p_agent4_authenticated_adjustment.py` rewritten to
  p167ca.v1 HMAC-attested approvals (P154 sign scheme + P156 keyring).
  Byte-level source_hashes re-verified from disk; payload binds
  security_id/symbol/type/effective_date/ratio/unit/factor/dates;
  factor recomputed (theoretical vs EXCHANGE_VERIFIED distinguished);
  tz-aware decision_cutoff mandatory; cancelled/superseded rejected;
  unresolved boundaries block adjusted eligibility; malformed trade
  dates rejected. 20 tests cover acceptance A–H incl. 100%-bonus
  factor 0.5 and 50%-rights theoretical factor 0.722222.
- **T02 C30–C34**: field clearance v2 — input sha256 enforced (abort on
  mismatch), per-symbol coverage spans (NO_CA_COVERAGE_FOR_PERIOD),
  verified-date proximity ±200d. Honest recount: 7,749
  NO_CA_COVERAGE_FOR_PERIOD / 371 CA_EVENT_WINDOW_UNVERIFIED / 21
  RAW_COMPARABLE — v1's 6,517 clears were over-claimed (2017–21
  requests predate app coverage FY2076+). 222 FY-overlap restrictions
  remain HOLD (no verified ex-dates for FY2072–75 windows).
- **T03**: CDSC SSL-unreachable; Vision OCR re-tested on merger PDF →
  0 chars (Devanagari unsupported). 39-doc human-review package
  delivered (hash/title/identity/missing-info/milestones).
- **T04 C35**: consumer heads inspected (A1 cf1ad4d4, A2 05d0058c/
  720c5d88, A3 74cc692c, A7 d2536fd7, A8 24ce3587, A11 defd9c72);
  C16–C35 resolution matrix + executed commands/results emitted.
  Cross-repo adjusted-series consumption PARTIAL — zero real events
  are authenticated yet (all DECLARED_UNATTESTED), which is correct.
