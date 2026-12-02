# P319 — Continuous NEPSE Market-Data Ingestion

Date: 2026-12-02 · Branch: `agent1/continuous-market-data-ingestion` ·
Baseline: PR #46 @ `673045ad`

Review-only producer. **`admitted_records=0` everywhere** — all output
lands in `data/staging/continuous_ingest/` (override:
`NEPSE_STAGING_ROOT`) pending Agent-8 authenticated release gate.

## Tool

`tools/continuous_ingest.py` — CLI:

```
run --date YYYY-MM-DD [--sources a,b,c] [--dry-run]
run --incremental [--max-days N] [--sharesansar-limit N]
status
reconcile --date YYYY-MM-DD
live
```

## Sources & lineage (T02, T05)

| Source | Lineage | Fields | Notes |
|---|---|---|---|
| `nepse_official_today_price` | G_OFFICIAL_NEPSE | OHLCV+turnover+txn_count+prev_close+security_id+exchange_ts | NEPSE official today-price history API via nepse-client anonymous token (no credentials). ~12-month retention — incremental window only. `size=500` page limit noted. |
| `sharesansar_history` | G_PUBLISHED | full per-symbol history JSON (omitnomis Pages) | Same upstream lineage as chukul/srijan archives (P312/P318) — corroboration, not independent. Incremental: skips symbols whose staged history already covers target (`NEPSE_SSAH_DIR` override). 0.4 s rate limit. |
| `yonepse_floorsheet` | G_FLOORSHEET | transaction tape → order-independent aggregates only (H/L/V/T/txn_count) | Independently acquired transaction evidence. **No candle reconstruction** — Agent-7 owns chronology/O/C semantics. Rows flagged `FLOOR_TAPE_FIELDS_ONLY`. |
| `nepse_live_snapshot` | G_OFFICIAL_NEPSE | market status + full floorsheet (~17 MB) | `live` command. `data_class` ∈ `EXCHANGE_OPEN_SNAPSHOT_DELAY_UNKNOWN` / `SESSION_WINDOW_STATUS_AMBIGUOUS` / `END_OF_DAY_OR_CLOSED_SNAPSHOT`; `real_time_claimed=false` always. |

HTTPS fetches use `curl` (system trust store) — documented workaround
for the local TLS-intercepting agent that breaks urllib certifi
(`official_nepse_source_probe`, `daily_collection`).

## Incremental model (T03)

`checkpoint.json` records `last_completed_date` per source.
`run --incremental` acquires only certified open sessions
(`calendar/trading_calendar.csv`) after the earliest checkpoint.
Raw payloads stored once at `raw/{source}/{date}.json` +
`manifest.jsonl` (sha256, bytes, retrieved_at). Re-runs are idempotent;
a changed republished payload is preserved as `{date}.r{n}.json`
(`REVISION_OBSERVED`), never overwritten.

## Freshness (T06)

`freshness.json` per source: `last_attempt`, `last_success`,
`last_session`, `consecutive_failures`, `total_failures`,
`missing_sessions` (open sessions after last success within 30-day
horizon), `last_error`. Exchange timestamps captured per row
(`lastUpdatedTime` → `exchange_ts`). All times UTC; session gating in
Asia/Kathmandu (NPT = UTC+5:45).

## Session completeness (T07)

`classify_session`: `CONFIRMED_TRADING` / `PROVIDER_OUTAGE` /
`CONFIRMED_NON_TRADING` / `MISSING_EVIDENCE`. Symbol rows carry
`trading_status`: `TRADED` / `QUARANTINED` / `MISSING_EVIDENCE`.
**No forward-fill** of absent canonical prices anywhere.

## Quarantine (T08)

Per-record flags (evidence review, never auto-reject):
`INVALID_GEOMETRY`, `NONPOSITIVE_PRICE`, `NEGATIVE_VOLUME`,
`NONINTEGRAL_VOLUME`, `DUPLICATE_KEY` (dropped, counted),
`REVIEW_IDENTICAL_ADJACENT` (identical OHLC vs prior session —
triggers review per P318 root-cause finding, does NOT reject),
`FLOOR_TAPE_FIELDS_ONLY`.

## Reconciliation (T05)

`reconcile --date` compares G_OFFICIAL_NEPSE vs G_PUBLISHED per
symbol-date across OHLCV; same-lineage republication reported
separately (`lineage_note` in output). Conflicts preserved verbatim —
no first-source selection.

## Live acquisition test (T11) — 2026-11-27 (verified_open)

| Source | Result |
|---|---|
| official today-price | OK — 353 rows, 182,699 B, sha256 `5b894104…` |
| yonepse floorsheet | OK — 2,486,274 B tape, 353 symbol aggregates, sha256 `9a9fb1c7…` |
| sharesansar_history | OK — 281/281 symbols fetched, 0 failed (incremental skip armed via `NEPSE_SSAH_DIR`) |
| live snapshot | OK — 17,596,693 B, exchange `isOpen=OPEN` asOf 14:55 NPT, class `EXCHANGE_OPEN_SNAPSHOT_DELAY_UNKNOWN` |
| reconcile | 353 pairs: **278 agree, 0 conflict, 75 single-source** |

Candidates: `candidates/2026-11-27.json` — 706 rows, all `TRADED`,
`admitted_records=0`.

## Integration contract (T09)

- **Agent 9 (scheduler)**: `run --incremental --max-days 10` after
  17:05 NPT on certified open sessions; check `status` exit JSON.
- **Agent 8 (release)**: consume `candidates/{date}.json` +
  `manifest.jsonl` hashes; P159 `release_gate_binding` unchanged.
- **Agent 7**: raw floorsheet tapes under `raw/yonepse_floorsheet/`
  feed timestamped reconstruction (contractId/time columns intact).
- **Agent 3/4/5/6**: freshness.json `missing_sessions` + per-row
  `exchange_ts`/`security_id` support lifecycle, CA-basis, txn-
  integrity and feed consumers. No module duplication.

## Resilience (T10)

Exponential backoff (3 attempts, 2 s·n), 30 s timeout, curl `--retry 2`,
source errors classified `PROVIDER_OUTAGE`/`INVALID_PAYLOAD` (never
crash the batch), checkpoint advances only on success, interrupted
acquisition resumes via checkpoint + hash-verified raw store.
`NEPSE_STAGING_ROOT`, `NEPSE_SSAH_DIR` env config; no credentials in
repo (anonymous token flow only).

## Known limitations

- Official today-price retention ~12 months → incremental only.
- `size=500` single page (≈353 symbols observed; revisit if universe
  grows past 500).
- Sharesansar full-history refetch per uncovered symbol (rate-limited);
  incremental skip relies on staged-file coverage check.
- Live snapshot delay unknown — labelled, never claimed real-time.
- Floorsheet O/C intentionally absent pending Agent-7 acceptance.

---

# P320 — Acceptance Hardening (2026-12-02, baseline b8d0304b)

## H34–H48 resolution matrix

| H | Defect | Resolution | Evidence |
|---|---|---|---|
| H34 | Raw bytes not preserved exactly | `store_raw` now takes exact `bytes`; P319 JSON-string encoding defect repaired by `repair_encoding_mismatches()` (yonepse 2026-11-27 recovered to manifest sha `9a9fb1c7…`) | `verify` → 0 mismatches |
| H35 | No per-session/source state | `state.json`: per source-date status OK/FAILED/INVALID_PAYLOAD/NON_TRADING + `retry_queue` | test_failed_session_stays_in_retry_queue |
| H36 | Checkpoint advanced unconditionally | `advance_contiguous` walks only contiguous satisfied sessions; failed session blocks all later dates | same test: cp ≠ 2026-12-03 |
| H37 | No retry of missed sessions | `run --incremental` prioritizes `retry_queue` days before window | code + state artifact |
| H38 | Floats for financials | All OHLCV/turnover emitted as canonical Decimal strings; NaN/Inf/invalid rejected (`_num`, `is_finite`) | TestNumericStrictness |
| H39 | Non-integral qty accepted | `_qty` integral-nonneg gate; tape aggregation excludes non-integral qty from volume (counts `nonintegral_qty`) | TestTapeAggregation |
| H40 | No txn arithmetic check | tape validates `amount ≈ qty*rate` (±0.01), counts `arith_mismatch` | test_arithmetic_mismatch_counted |
| H41 | Contract duplicates inflate | contractId dedup before aggregation; `dup_contracts` counted, volume/turnover cannot inflate (provisional pending Agent-5 canonical module) | test_duplicate_contract_not_inflated |
| H42 | Conflicting dups silently dropped | identical → `IDENTICAL_DUPLICATE` skip; differing → BOTH retained + `CONFLICTING_DUPLICATE_QUARANTINED` | test_duplicate_key_rejected |
| H43 | Reconcile compared 5 fields only | now OHLCV+turnover+txn_count; missing-vs-present is `partial_field_coverage`, never a conflict; source bytes hash-verified first; per-row evidence binding | reconcile 2026-11-27 |
| H44 | Non-atomic writes | `_atomic_write` tmp+fsync+os.replace everywhere; orphan `.tmp*` ignored by verify | test_orphan_tmp_does_not_corrupt |
| H45 | No concurrency guard | `fcntl` exclusive `.ingest.lock` around run_day | code |
| H46 | Dry-run mutated state | fully non-mutating: no raw/manifest/checkpoint/freshness/state/candidates/report writes | test_dry_run_writes_nothing |
| H47 | Failures returned rc=0 | `run`/`--incremental` exit 1 when any required source fails; `verify` exits 1 on mismatch | CLI |
| H48 | HTTP status/schema unchecked | curl `-w %{http_code}`; non-2xx rejected; per-source schema validation (official `content[]` non-empty, floorsheet `transactions[]`, sharesansar `cols`+`rows`); TLS verification kept ON | code |

Plus: `PARTIAL_SESSION` classification, per-security freshness
(`freshness.json.securities`), prev-session candidate loading for
`REVIEW_IDENTICAL_ADJACENT`, calendar-driven session class (Sunday
verified_open works — no weekday logic), floorsheet aggregates kept
`FLOOR_TAPE_FIELDS_ONLY` separate from OHLCV, `rebuild` reproduces
reports from preserved bytes with zero network, `bundle` exports a
`nepse-release-manifest/2`-compatible staging package
(`admitted_records=0`, `release_gate_required=true`,
`self_activation=FORBIDDEN`).

## T03 producer–consumer evidence (2026-12-02)

- **Rebuild (zero network)**: `rebuild --date 2026-11-27` → hash repair
  + 706 candidate rows reproduced, `CONFIRMED_TRADING`.
- **Verify**: `verify` → `{"mismatches": [], "verified": true}` across
  entire raw store.
- **Reconcile**: 353 pairs — 278 `partial_field_coverage` (all common
  fields agree; `txn_count` absent on G_PUBLISHED), 0 conflicts,
  75 single-source, `source_bytes_verified=true`.
- **Bundle**: `staging_bundle_2026-11-27.json` sha256 `3799c041…`,
  `admitted_records=0`.
- **Unauthorized admission**: `tools/release_gate.py apply` →
  `admitted=0`, `BLOCKED_APPROVAL` (`request_sha256_mismatch` without
  valid approval).
- **Agent-9 scheduler**: no Agent-9 branch/module exists in repo —
  scheduler contract is `run --incremental` CLI (documented); Agent-8
  `agent8/canonical-release@72d0adbe` already consumes
  `nepse-release-manifest/2` bundles (evidence
  `agent9_manifest_v2_integration_2026-12-02o.json`, dry-run OK,
  6 rejection cases enforced). Cross-repo consumer run =
  BLOCKED_EXTERNAL (scanner-pro checkout not present).
- **Agent-5 contract dedup**: canonical module not delivered (Agent-7
  t06 evidence: 4,443 FAIL_TXN_GT_UNIQUE unresolved pending Agent-5);
  producer implements provisional contractId dedup flagged as such.
- **Newer sessions**: none — 2026-11-27 is latest certified open
  session; zero re-downloads performed for reproduction.

## Tests

`test_continuous_ingest` — 29 tests (15 original + 14 P320 acceptance).
All fixture-based; no network in CI.
