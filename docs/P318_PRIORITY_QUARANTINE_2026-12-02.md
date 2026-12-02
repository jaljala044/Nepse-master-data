# P318 — Priority Quarantine Closure

Generated: 2026-12-02 · Branch: `agent1/historical-ohlcv-acquisition-2017-onward` (PR #46) · Baseline: `03dd415e`

`admitted_records=0` · `production_activation=false`

## T01 — 2026-06-26 session adjudication (Agent-8 p95 boundary)

Agent-8's `p95_boundary_recovery_2026-12-02k.csv` @ `aedcd08a`: the entire 2026-06-26 session was quarantined — 359 `nepse_official` rows + 274 ShareSansar rows, all `repeats_quarantine_match`, breaking 95-session contiguous tails for **189 symbols**.

Per-record adjudication against the **p213 floorsheet transaction tape** (hf, `VERIFIED_CONTRACT_ORDER`, plus raw `time`-order verification for priority symbols):

| Decision class | Symbols | Request |
|---|---:|---|
| TAPE_CONFIRMS_PUBLISHED | 267 | ADMISSION_CANDIDATE (tape + published agree; repeat is genuine) |
| TAPE_PARTIAL_MATCH_HLV | 74 | HOLD (H/L/V match; O/C dispute → ordering review) |
| TAPE_REFUTES_PUBLISHED | 18 | CORRECTION_CANDIDATE (stale vendor carry — tape values proposed) |

All 189 priority symbols covered. Record-level decisions + P159 gate bindings in staging (hash-bound); nothing admitted.

## T02 — `repeats_quarantine_match` root cause (H20–H24)

Traced to `repeated_session_classifier.classify_repeated`: identical OHLCV on adjacent accepted sessions → `CANDIDATE_REQUIRES_TRADE_EVIDENCE` (upstream artifact scanner-pro#14985599288). It is **not** proof of stale carry — illiquid symbols legitimately repeat.

All 38,205 P317-triaged records re-adjudicated against tape H/L/V:

| Root cause | Records |
|---|---:|
| GENUINE_REPEAT_OBSERVATION (tape confirms) | 18,849 |
| STALE_VENDOR_CARRY (tape contradicts) | 5,853 |
| IDENTITY_OR_LIFECYCLE_BLOCK | 13,428 |
| INVALID_PRICE_OR_EVIDENCE | 75 |

Every overlapping blocker preserved per record (`reasons` + `all_groups` carried through). No wholesale transfer to Agents 5/7 — 5,853 records now have tape-specific correction evidence instead of an inherited label.

## T03 — 411 absent w200 pairs

Targeted staged-source probe (no endpoint re-pulls): **0 pairs have any staged OHLCV source**. Tape-state decomposition:

- **312 NO_TRADES_IN_TAPE** — complete floorsheet exists for the session, symbol has zero transactions → consistent with non-trading/halt (still needs Agent-8/Agent-3 confirmation; NOT confirmed gaps)
- **99 NO_TAPE_FILE** — no reconstruction coverage for that date → genuinely unverifiable

## T04 — SYPNL 2026-01-14 resolved

Published lineage (srijan/chukul — one upstream) says close=1383; **NEPSE official + floorsheet time-ordered last trade (14:59:59.711 @ 1385.00) + contract-order last_rate all say 1385**. Decision: `PROPOSE_CLOSE_1385_HOLD_P315_1383` — two independent witnesses vs single-lineage dissent.

## T05 — Field certification: 207 / 8,348

Critical lineage finding: **all published OHLCV archives share ONE upstream** (chukul vs srijan empirically ~99.6% identical). Only floorsheet tape (G_FS) is independent → consensus requires G_FS support.

- **207 certified** (79 field-level P315 provenance + 128 record-level P316 hash-bound)
- **8,141 rejected `CA_BASIS_UNRESOLVED`** — the missing-pair set is dominated by NICL/NABIL CA-flagged pairs; unresolved price basis → rejected pending Agent-4
- Restrictions kept: Agent-5 dedup pending, Agent-7 chronology, FIELD_ONLY_NOT_CANDLE

## T06 — P170 reassessment (42,483 suspension-suspect pairs)

- **36,670 STILL_UNEXPLAINED_MISSING** — active ordinary equity in canonical master, no verified rows, no P170 suspension finding
- **5,813 IDENTITY_RESOLVED_LIFECYCLE_DATES_UNKNOWN** — identity certified, effective dates unverified
- Missing observations do not establish suspension — cohort remains open pending Agent-3 lifecycle dates

## Artifacts

`p318_june26_decisions`, `p318_repeat_rootcause`, `p318_w200_targeted_probe`, `p318_sypnl_decision`, `p318_field_certification`, `p318_p170_reassessment`, `p318_agent8_handoff`, `p318_review_manifest`, `p318_staging_manifest`, `p318_final_report` + tool + 14 tests. Oversized detail in `data/staging/p318_priority_2026-12-02/` (hash-bound).

## Blockers

Agent-3 lifecycle dates, Agent-4 CA basis, Agent-5 dedup, Agent-7 chronology/ordering, independent approval. **STATUS: BLOCKED_PENDING_DEPENDENCIES**
