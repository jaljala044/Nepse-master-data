# P317 — Historical OHLCV Quarantine Resolution & Recovery Completeness

Generated: 2026-12-02 · Branch: `agent1/historical-ohlcv-acquisition-2017-onward` (PR #46) · Baseline: `a19ae277`

`admitted_records=0` · `production_activation=false`

## Headline findings

### T01 — Inventory reconciliation (H13–H19 corrected)

| Layer | Rows / sessions |
|---|---:|
| Verified tier-A keys | 213,051 |
| Partially verified | 159,690 |
| Quarantined | 152,463 |
| Union all partitions | 525,204 |
| Open sessions 2017+ | 2,271 |

153 zero-verified-bar sessions decompose exactly: **146 quarantine-covered + 2 partial-only (2020-05-12/13, COVID) + 5 true zero-bar** (2018-11-11/12/13, 2018-12-05, 2021-03-07). P315's "153 missing sessions" and P316's "5 zero-bar sessions" are both correct under their own partition scopes — now reconciled.

### T02 — Quarantine triage: 38,205 records on 146 sessions

| Group | Records |
|---|---:|
| AWAITING_TRANSACTION_INTEGRITY (`repeats_quarantine_match` dominant: 38,066) | 38,066 |
| AWAITING_IDENTITY_VERIFICATION | 64 |
| IRRECOVERABLE_CURRENT_EVIDENCE | 75 |
| RECOVERABLE_THROUGH_EXISTING_EVIDENCE / AWAITING_INDEPENDENT_ADMISSION | **0** |

Dominant blocker is `repeats_quarantine_match` — the repeated-session/duplicate-contract problem owned by Agents 5/7, not missing data. No record promoted.

### T03 — P315 candidate reassessment: all 35,527 already exist

Every P315 RECOVERY_CANDIDATE overlaps a non-verified partition row: **35,409 quarantine + 118 partial + 0 verified + 0 genuinely new**. Values agree with partition rows except **1 conflict** (`2026-01-14:SYPNL`, quarantine). P315's candidates were re-discoveries of already-staged quarantined observations — flagged for reviewer adjudication, not new acquisition.

### T04/T05 — Agent-8 gap reconciliation (`d50d7b2e`)

258,973 ledger rows → **115,215 unique symbol-date pairs** (overlapping horizon windows deduplicated):

- **108,157 already in partition** (partial/quarantine tiers — Agent-8's canonical release counts verified-tier only)
- **7,058 no evidence anywhere**
- `trade_evidence_no_canonical_row` unique pairs: **1,838** (deduped; per-horizon rows sum 3,942)
- **w200 warmup**: 20,578 pairs → 20,167 already-in-partition, **411 no-evidence** — the true recent-warmup acquisition gap

### T06 — NICL/NABIL: 1,376 pairs, all NO_ROWS_ANY_PARTITION

Both symbols: `eligible_trading_candidate` (P168), **0 verified rows 2017+**, but 1,806/1,999 rows exist in partial+quarantine tiers 2019–2026 — all carrying `lifecycle_missing_conflicting_or_ineligible`. The 1,376 P316-missing pairs (2017→2021-03) lack staged evidence entirely. Blocked on Agent-3 lifecycle/identity evidence + unverified CA events (BONUS/RIGHT, no dates). No candles fabricated for suspension-suspect periods.

### T07 — Five sessions: endpoint exhaustion confirmed live

Chukul `bydate` floorsheet probed live 2026-12-02 → `[]` for all 5 dates (endpoint alive; coverage ~2023-03+). Per-symbol historydata starts 2019-07. NEPSE official history = ~12-month retention. ShareSansar staged = 2024–2026. **No new permitted source reaches these dates** — srijan single-lineage O/C remains the blocker.

### T08 — Field-level corrections: 8,348 prepared

All P316 `CANDIDATE_CONSENSUS` fields → `PARTIAL_FIELD_CORRECTION` requests (field-scoped P159 binding, `FIELD_ONLY_NOT_CANDLE`) — valid field evidence preserved without promoting incomplete candles. CSV committed; full requests in staging.

### T09 — Expanded universe (P168/P169, 2015+)

281 effective-dated identities × 2,720 sessions → **54,740 missing pairs**, split honestly:
- **12,257** — symbols WITH verified rows elsewhere → genuine gap candidates
- **42,483** — symbols with ZERO verified rows ever (NLO, BNL, UAIL, HLI, NICL, NABIL…) → suspension/halt-suspect cohort needing lifecycle evidence, NOT confirmed gaps

## Artifacts

`p317_inventory_reconciliation`, `p317_quarantine_triage_summary`, `p317_p315_candidate_reassessment`, `p317_agent8_gap_reconciliation`, `p317_nicl_nabil_investigation`, `p317_missing_sessions_probe`, `p317_field_correction_requests` (JSON+CSV), `p317_expanded_universe_coverage`, `p317_agent8_handoff`, `p317_review_package_manifest`, `p317_staging_manifest`, `p317_final_report` + tool + 18 tests.

Oversized detail (triage CSV, Agent-8 no-evidence pairs, NICL/NABIL detail, expanded-universe missing, field requests JSON, probe payloads) in `data/staging/p317_quarantine_2026-12-02/` + `p317_inputs/`, SHA-256-bound.

## Blockers

Transaction-integrity dedup (Agent-5), chronology/close semantics (Agent-7), identity/lifecycle eligibility (Agent-3 — NICL/NABIL + suspension cohort uncovered), CA basis (Agent-4), independent approval (all records). **STATUS: BLOCKED_PENDING_DEPENDENCIES**
