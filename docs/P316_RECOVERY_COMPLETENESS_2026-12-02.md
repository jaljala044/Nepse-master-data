# P316 — Historical OHLCV Recovery Completeness + Admission Preparation

Generated: 2026-12-02 · Branch: `agent1/historical-ohlcv-acquisition-2017-onward` (PR #46) · Baseline: `c12b383c`

`admitted_records=0` · `production_activation=false`

## Headline correction vs P315

P315 treated "session missing from the **verified** partition" as a data gap and produced 35,527 candidates. P316 computes the gap correctly: a pair is missing only when **no partition** (verified + partially_verified + quarantine) holds a row, and the universe is restricted to identity-master securities.

**Result: the true acquisition gap nearly vanishes.**

| Metric | P315 (verified-only) | P316 (all partitions) |
|---|---:|---:|
| Sessions evaluated (2017+) | 153 zero-bar | 2,271 open sessions |
| Symbol-date pairs evaluated | 47,438 | 376,827 |
| Missing pairs | 47,438 | **2,323** |
| Recovery candidates | 35,527 | **0** |

The 148 "missing" sessions were **quarantined-tier data** (e.g., 2025-12-03: 332 quarantine rows; 2024-06-06: 238) — present but failed verification gates, a quarantine-resolution problem, not acquisition.

## True remaining gap: 2,323 pairs — all UNRESOLVED

- **5 zero-bar sessions** (no rows in ANY partition): 2018-11-11/12/13, 2018-12-05, 2021-03-07 — exactly the chukul-missing VERIFIED_OPEN dates. Only G_SRIJAN(+G_FS for H/L/V/T) reports → open/close single-source → no consensus.
- **NICL (781) + NABIL (595)** dominate the rest — concentrated 2017–2019, `ca_basis_review=True`; H/L/V/T consensus exists but open/close single-source (consistent with suspension/halt periods where vendors omit O/C).
- **0 RECOVERY_CANDIDATE** — fail-closed: nothing reaches ≥2 independent lineage groups on a full candle. No values fabricated, no interpolation.

## Task results

- **T01** — Universe = union of srijan+floorsheet ∩ 281-symbol identity master, all 2,271 open sessions 2017+; non-master symbols excluded (P315's unresolved count was inflated ~7× by them).
- **T02** — Partial-session gaps computed: 2,266 partial + 5 zero-bar sessions; missing = absent from all three partitions.
- **T03** — Lineage by documented acquisition path (P312): G_SRIJAN/G_CHUKUL/G_FS; sharesansar/ShareHub corroboration only.
- **T04** — All votes raw/unadjusted; `adj_*` never read; p223 CA-event symbols flagged `ca_basis_review` (1,376+ pairs).
- **T05** — Agent-7 `eac72479` honored (chukul tape order disproven, oc_eligible=0 — tape order never used); floorsheet votes carry `FLOORSHEET_UNRESTRICTED_PENDING_AGENT5_DEDUP`.
- **T06** — `NEPSE_STAGING_ROOT` configurable; SHA-256 before every parse (4,802 artifacts hashed); 0 source errors; conflicting duplicates raise.
- **T07** — Per-record `source_artifacts` + per-field supporting/dissenting in staging shards; staging manifest hash-binds all oversized artifacts.
- **T08** — P315's 11,911 unresolved reprocessed: ~9,600 were never missing (quarantine/partial present); true residual 2,323 needs chukul bars for 5 dates or a second independent source for NICL/NABIL O/C — none staged.
- **T09** — Gate-compatible request shards emitted per year (P159 `release_gate_binding`, `p150.approval.v1`, `p316_recovery_v2`); Agent-3's p166 interface already VERIFIED the identical contract on P314 (1,352 bindings, 0 mismatches).
- **T10** — `p316_release_reconciliation`: 0 overlap with any partition; Agent-8 canonical release builds on the same verified partition → potential new records = 0 (no candidates).
- **T11** — 12 tests: universe completeness, partition accounting, overlap=0, staging hashes, gate-binding recompute, CA flags, determinism, no-admission.
- **T12** — Committed: index/inventory/ledger/gate-index/staging-manifest/reconciliation/report/hash-manifest + tool + tests + doc. Oversized shards (~460MB) in `data/staging/p316_recovery_2026-12-02/`, SHA-256 bound in manifest.

## Bottom line

**STATUS: BLOCKED_PENDING_DEPENDENCIES** — the 2017+ OHLCV acquisition gap is effectively closed at the collection layer: remaining work is quarantine-gate resolution (148 sessions' worth of Tier-D/C data) and 2,323 pairs needing evidence that does not exist in staged sources. No new downloads were justified — permitted endpoints already captured.
