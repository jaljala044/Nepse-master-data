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

---

# P321 — Final Acceptance (2026-12-02, baseline cf1ad4d4)

## H49–H62 resolution matrix

| H | Resolution | Evidence |
|---|---|---|
| H49 | `verify_stored` now bidirectional: every manifest record checked for existence + sha256 + byte length; every raw file must be manifested; malformed manifest lines fail | TestManifestIntegrity (3 tests) |
| H50 | Unmanifested raw files rejected | test_unmanifested_raw_file_fails |
| H51 | Revisions preserved: `.r{n}` for date-keyed AND ShareSansar per-symbol payloads (republished history → `REVISION_OBSERVED`, original retained) | fetch_sharesansar_day revision path |
| H52 | Strict txn gate: invalid qty/rate/amount or `amount≠qty×rate` (>0.01, no authenticated rounding policy) → excluded from H/L/V/T/txn_count entirely | TestTxnPolicy B |
| H53 | Conflicting contractId duplicates (different price/timestamp) → both quarantined, neither aggregates; missing contractId → `restricted_no_contract_id`, excluded per Agent-7 t06 policy | TestTxnPolicy C/D |
| H54 | Normalized rows bind `evidence{file,sha256}`; revised payloads resolve to exact `.r{n}` path+hash | normalize_records + store_raw |
| H55 | Reserialized-vs-original distinguished: `raw_bytes` preserved verbatim; manifest `bytes` = exact length | store_raw(bytes) |
| H56 | All state writes atomic; dry-run skips lock file creation AND all source writes incl. ShareSansar | test_dry_run_writes_nothing + lock guard |
| H57 | `SOURCE_DATE_MISMATCH` quarantine when source-reported date ≠ requested | TestDateValidation |
| H58 | `UNKNOWN_CALENDAR` state — dates absent from calendar never classified NON_TRADING; `_calendar_staleness` warns on uncovered would-be sessions | status output |
| H59 | Per-source/session/security retry obligations in state.json + retry_queue prioritized by `run --incremental` | existing + P320 |
| H60 | Agent-5/Agent-7 coordination: contractId dedup implements Agent-7 t06 policy (353 resolved via contract IDs; 4,443 unresolved flagged); no competing broker-intelligence module built | aggregate_floorsheet_tape docstring |
| H61 | `PARTIAL_SESSION`, per-security freshness, prev-session adjacent review retained from P320 | unchanged |
| H62 | Real `nepse-release-manifest/2` bundle + payload dir — verified against consumer REQUIRED_KEYS, not just labelled | consumer dry-run below |

## Actual consumer executions (producer cf1ad4d4→new head)

- **Agent-9 scheduler** `jaljala044/nepse-elite-ai-scanner-pro` PR #546
  @ `bda0c10d` (`scripts/staging_refresh_orchestrator.sh` +
  `staging_release_refresh.py`) — inspected exact head.
- `staging_release_refresh.py --dry-run` on our bundle:
  `DRY-RUN OK: staging_bundle_rel-2026-11-27a_2026-12-02a files=4
  rows=706 blocked=[] aggregate=332184cc16eb6602`
- Full orchestrator run (fixture state dir): manifest validated →
  applied → checkpoint + freshness recorded, rc=0.
- Negative tests: `admitted_records=5` → `REJECT rc=2`; corrupted
  `payload_sha256` binding → `REJECT rc=2`.

## Corrected November 27 reconstruction

Strict txn gate on 42,821 tape transactions: **0 invalid, 0
conflicting, 0 restricted, 0 arithmetic mismatches, 0 duplicate
contracts** — tape aggregates now match official exactly
(e.g. NABIL V=47,616 T=26,501,345.5 txn=300 on both lineages).
Candidates regenerated: 706 rows (353 official + 353 tape), all
TRADED — count preserved because evidence was genuinely clean, not
artificially.

## Calendar investigation (T03)

Certified calendar open-coverage **ends 2026-11-27**. Official
today-price probe: 11-28/29 empty (non-trading), **11-30 (358 rows),
12-01 (350), 12-02 (366) are real sessions missing from calendar** —
coverage gap, not closure. Acquired all three (716/700/732 candidate
rows each) into staging as `NOT_IN_CALENDAR`/`MISSING_EVIDENCE` —
calendar owner must certify before they count as sessions.
`_calendar_staleness` now reports 4 uncovered would-be dates
(11-29,30,12-01,02) with `stale=true`.

## Operational cycle evidence

Acquisition ✓ (3 new sessions) · partial/retry/interrupt ✓ (P320
tests) · revision detection ✓ · corruption rejection ✓ (verify +
consumer REJECT) · research bundle consumption ✓ (orchestrator
applied, admitted=0) · freshness ✓ · unauthorized admission rejected
✓ (release_gate BLOCKED_APPROVAL + consumer rc=2).

## Tests

`test_continuous_ingest` — **39 tests** (15 + 14 P320 + 10 P321
acceptance), all fixture-based.

## Remaining external dependencies

- Calendar owner/Agent-6: certify 2026-11-30→12-02 sessions (evidence
  staged, official-source verified) and extend calendar coverage.
- Agent-5: canonical contract-level dedup module (producer dedup is
  provisional contractId-level per Agent-7 t06).
- Agent-8: authenticated release-gate approval for any admission.
- Agent-7: tape O/C chronology (producer emits H/L/V/T only).

---

# P322 — final ingestion handoff (H63–H72)

Baseline `40397bd6`. Aligned `aggregate_floorsheet_tape` with Agent-7's
`t13_strict_timestamp` v2 contract (updated same-day): duplicate key is
now the full tuple `(timestamp_us, contract_id, symbol, qty, rate, amt,
buyer, seller, rounding_diff)` — any field difference under one
contractId is a conflict; deviations ≤0.01 are `rounding_review`, never
silently accepted.

## H63–H72 resolution matrix

| H | Resolution |
|---|---|
| H63 | Exact arithmetic required: `amount == qty*rate` unless an authenticated rounding policy exists; deviations ≤0.01 → `RESTRICTED_ROUNDING_REVIEW`, contribute nothing |
| H64 | Dup comparison now includes buyer, seller, security id, time, qty, rate, amt — buyer-broker difference under same contractId = `CONFLICTING_DUPLICATE` |
| H65 | `qty == 0` → `EXCLUDED_ZERO_QTY`, excluded from eligible aggregates |
| H66 | Every input txn gets an explicit disposition; counts reconciled (`disposition_reconciled`) |
| H67 | Manifest byte-length required and verified; missing/malformed → verification failure |
| H68 | Conflicting manifest entries for same artifact rejected; path escapes rejected |
| H69 | Incremental dry-run writes nothing (lock file included) — tested |
| H70 | Empty certified calendar → `stale=true` (`last_open is None`) — never unrestricted freshness |
| H71 | See T03: calendar-certification evidence package `evidence/p322_calendar_certification_2026-12-02.json` |
| H72 | Integration executed against Agent-9 @ `bda0c10d` + Agent-8 release gate (see P321); P322 re-verified after txn-gate change |

## Corrected transaction disposition ledger (Nov 27, corrected rules)

Re-aggregated from preserved raw bytes (`verify` clean):

- input 42,821 → **ACCEPTED 42,821**, IDENTICAL_DUPLICATE 0,
  CONFLICTING_DUPLICATE 0, INVALID_* 0, RESTRICTED_* 0,
  `disposition_reconciled=true`, 353 tape rows.
- 706 candidate rows preserved **because evidence is genuinely clean**,
  not artificially.

New uncovered sessions under same gate (all clean):
11-30: 42,776 accepted / 358 rows · 12-01: 44,840 / 350 ·
12-02: 48,001 / 366.

## Calendar certification handoff (T02)

`evidence/p322_calendar_certification_2026-12-02.json` — per-date:
official + floorsheet raw artifact hashes/bytes/retrieval timestamps,
floorsheet transaction counts, session class, decision proposal,
restrictions. Fourth uncovered date **2026-11-29** investigated:
official `content[]` empty (INVALID_PAYLOAD), yonepse HTTP 404 →
`MISSING_EVIDENCE`, proposal `PROPOSE_NON_TRADING_REVIEW` (Sunday;
NOT certified — awaiting calendar owner).
11-30/12-01/12-02: both sources returned full sessions →
`PROPOSE_OPEN_REVIEW`. All restrictions (`NOT_IN_CALENDAR`,
`MISSING_EVIDENCE`) preserved; no auto-certification.

## Tests

`test_continuous_ingest` — **45 tests** (15 + 14 P320 + 10 P321 +
6 P322 acceptance), all fixture-based except one labelled incremental
dry-run that performs fetches but asserts zero filesystem delta.

---

# P323–P327 — data continuity, calendar evidence, recovery, access, integration (2026-12-03)

Branch `agent1/p323-p327-data-continuity` (from `6e3ec5ea`). Frozen
P322 core preserved except two independently-reproduced defect fixes.

## Reproduced-defect repairs (per freeze rule)

- **D-P322-01 (Agent-11, HIGH)**: `_raw_path`/`store_raw` accepted
  `a/../../escape` → writes outside `raw/`. Fixed: `_safe_component`
  rejects `/`, `\`, `..`, dot-prefix, NUL; resolved-path containment
  check under `RAW`. Regression test added.
- **P326 portability (Agent-11 BLOCKED_EXTERNAL + local repro)**:
  manifest stored absolute paths → copied staging failed `verify`.
  Fixed: manifest `file` now STG-relative (`raw/...`); `verify_stored`
  resolves relative entries anchored at STG with escape rejection;
  backward-compatible with absolute entries. Existing manifest migrated;
  shared copy at
  `…/Nepse-master-data/data/staging/continuous_ingest` verifies clean
  via `NEPSE_STAGING_ROOT` from a foreign worktree (63 MB, 294 artifacts).

## P323 — post-2026-12-02 continuity

Today = 2026-12-03 10:52 NPT (session in progress). No completed
sessions exist after 2026-12-02. Probed 2026-12-03: official
`content[]` = 48 in-progress rows (sha `6a3d6850…`), floorsheet 404
(not yet published) → `MISSING_EVIDENCE`, in retry queue — NOT
classified as missing history. Index probe: `getNepseIndex` live
(snapshot delay unknown, `real_time_claimed=false` semantics).

## P324 — calendar evidence completion

`evidence/p322_calendar_certification_2026-12-02.json` extended →
P324: 2026-11-27 bound (VERIFIED_OPEN, 353/353); 11-29 reassessed
(empty official + 404 tape → PROPOSE_NON_TRADING_REVIEW, never
closure); 11-30/12-01/12-02 → PROPOSE_OPEN_REVIEW. **Discrepancy
resolution**: official vs floorsheet symbol sets now proven IDENTICAL
for all four dates using full 574-instrument `getSecurityIDKeyMap`
SID→symbol mapping (earlier apparent diffs were bond/fund keyspace +
unmapped SIDs, not missing coverage). Counts equal per date.

## P325 — historical missing-data recovery

`evidence/p325_deduplicated_recovery_ledger_2026-12-03.json`:

- Agent-7 inventory (b177fafb): 76 missing sessions = 32
  NO_LOCAL_SOURCE + 44 SOURCE_AVAILABLE_NOT_RECONSTRUCTED.
- **Recovered all 44** via official today-price API → raw bytes +
  manifest + candidates (336–366 rows each, all OK).
- 7 partial sessions (2015-06-01, 2016-02-21/04-05/08-08/08-09/08-10/
  11-30): BLOCKED_NO_TAPE_ANY_ARCHIVE — verified header-only in
  rajeevpaudel, absent in kaggle/nepse_historical/maze/samir/chukul;
  official API rejects pre-2026 (HTTP 500); unresolved preserved.
- Agent-6's 291 field candidates + Agent-10's 1,489-request ledger v2
  deduplicated into the ledger; no re-derivation, no estimation.
- Official API window documented: 2026-only; earlier → HTTP 500.
- w200 eligibility: Agent-8 reports 411 no-evidence pairs; recovery
  reduces but does not eliminate; per-symbol assessment is Agent-7/8.

## P326 — shared evidence accessibility

- 290→294 raw artifacts + manifests + candidates + reports now at the
  shared staging root (main checkout `data/staging/continuous_ingest`,
  63 MB) — accessible to all agent worktrees via
  `NEPSE_STAGING_ROOT`.
- `verify` passes from foreign STG root with new code (test + live run).
- Agent-10's official-candidate regeneration inputs (candidates/*.json,
  raw payloads, manifest) included in the shared copy.
- Old frozen head `a9b92220` cannot verify STG-relative manifests —
  consumers must use this branch's head or later.

## P327 — actual application integration

Executed against **latest** Agent-9 PR #546 head `6c85524f` (not the
obsolete `bda0c10d` pin) + Agent-8 release producer @ `3167343c`:

- Agent-8 bundle `rel-2026-12-02n_2026-12-02s` (23 files, 549,805 rows)
  through `staging_refresh_orchestrator.sh --import-db` (DuckDB):
  validated → imported 20 tables → VERIFY-OK → SQL readback →
  freshness `stale=true, production_recommendation=BLOCKED` →
  checkpoint committed. rc=0.
- Idempotent re-run: verified-intact skip, rc=0.
- Interruption recovery: stale `in_progress.json` → committed
  generation verified before restart.
- **Failed-import rollback**: bundle `…_12-02r` + failing readback →
  import rolled back; `staging_release_state` active=`s`,
  `last_failure.json`=`failed_generation r`, checkpoint unchanged.
- **Rejection cases**: Agent-1 acquisition bundle (no certification
  bindings) → `REJECT: certification-summary binding missing`;
  P321 tamper cases still REJECT rc=2.
- Application endpoint readback: BLOCKED_EXTERNAL (no deployed app;
  orchestrator `--app-url` path unexercised). SQL readback executed.
- Evidence: `evidence/p327_application_integration_2026-12-03.json`.

## Tests

`test_continuous_ingest` — **47 tests** (45 + 2 P326 portability/
path-escape regression).

## Status

P323 PARTIAL (no completed post-12-02 sessions exist; 12-03 in-progress
evidence captured) · P324 READY_FOR_REVIEW (package delivered) ·
P325 PARTIAL (44/76 sessions recovered; 7 tape gaps + pre-2026
official blocked at source) · P326 INTEGRATION_PASS (shared staging
verified from foreign root) · P327 INTEGRATION_PASS (consumer+DB+
rollback executed; app endpoint BLOCKED_EXTERNAL).
`admitted_records=0` throughout; no merge, no production activation.

---

# P328–P332 — historical recovery integration (2026-12-03)

Branch `agent1/p328-p332-recovery-integration` (from `21bcfb3d`).

## P328 — recovered-session reconciliation

`tools/p328_recovered_session_reconciliation.py` →
`evidence/p328_recovered_session_reconciliation_2026-12-03.json`:
44 dates × ~350 symbols = **15,424 official records** verified against
three independent local sources:

| source | compared | agree_fields | conflict_fields | note |
|---|---|---|---|---|
| srijan daily | 15,422 | 92,527 | **5** | near-total agreement (same NEPSE-history lineage) |
| chukul tape H/L/V/T/n | 15,424 | 73,276 | 3,844 | dominated by `low` (2,122) — systematic odd-lot/secondary-trade basis diffs (~50/date, concentrated symbols); consistent with existing `odd_lot_low_reconciliation` evidence; V/T/n agree (1 conflict each) |
| ShareSansar history | 12,201 | 73,203 | 3 | partial coverage (3,223 symbol-dates absent — history depth limit) |

All conflicts preserved per-record with provenance; no first-source
selection. Official OHLCV recovery is NOT floorsheet recovery.
Artifacts delivered via committed evidence + shared staging.

## P329 — remaining 32 sessions classified

`evidence/p329_remaining_session_classification_2026-12-03.json`:
all 32 = `BLOCKED_NO_TAPE_ANY_ARCHIVE` — rajeevpaudel files verified
header-only (all 32), no kaggle/hist/chukul/hf/mazino/samir/yonepse
coverage, official API rejects pre-2026, srijan daily bars exist
(84–190 rows, single lineage). Partial-7 preserved. Agent-7's
2,313,342 contract-ID recovery (t05_final_integration @3f5e1b2a)
resolves hf intraday identity restrictions — does NOT recover these
dates (hf ends 2026-08-26; dates are 2015–2020).

## P330 — consumer-environment acceptance

`tools/p330_shared_staging_verify.py` (stdlib-only, manifest-driven)
executed from **all four consumer worktrees**: agent6, agent8,
agent10, agent11 — each **VERIFIED 334/334 records, 0 problems**
(sha256 + byte-length + relative-path + unmanifested/conflict gates).
Agent-11 independently authenticated real payloads (2621bab1:
178,438 txns all ACCEPTED). Agent-10's `data` symlink resolves to
shared staging; regeneration inputs present. Evidence:
`evidence/p330_shared_evidence_consumer_acceptance_2026-12-03.json`.

## P331 — H80–H83 security acceptance

Three reproduced defects fixed (tests in `TestH80H83SecurityAcceptance`):
- **A** unknown source → `validate_sources` rejects before any write
- **B/C** impossible/non-ISO dates → `validate_day` (regex + real
  calendar date) at run_day/rebuild/bundle/reconcile/verify entry
- **E** invalid input + nonexistent staging → `store_raw` validates
  components BEFORE `_paths()` mkdir — zero mutation
- **D/F** symlink containment + revision manifest equivalence —
  already defended by `_raw_path` resolve+containment; regression
  tests added. D-P322-01 coverage preserved (47+6=53 tests total).

## P332 — continuous ingestion + application integration

- 2026-12-03 probed twice (12:52/12:58 NPT, session in progress):
  official rows grew 48→324; republished payloads preserved as
  `.r1`/`.r2` REVISION_OBSERVED; floorsheet 404 → MISSING_EVIDENCE +
  retry queue. In-progress intraday kept separate from daily finals.
- Consumer re-executed at **latest** Agent-9 PR #546 head
  `3670b9ea`: orchestrator → Agent-8 bundle s → DuckDB import (20
  tables) → VERIFY-OK → SQL readback → freshness `stale=true,
  BLOCKED` → checkpoint committed, rc=0.
- **Actual backend endpoint**: FastAPI app launched from agent9-wt
  @3670b9ea — `GET /health` → `{"status":"ok","mode":"research_only"}`;
  `GET /v1/market-health` → honest `insufficient_evidence` /
  `PRESERVE_CAPITAL` (fail-closed, no fabricated score).
- Rollback/idempotency/interruption-recovery verified at 6c85524f
  (P327 evidence); bundle s re-committed cleanly at 3670b9ea.
- Agent-1 bundles remain correctly REJECTED without Agent-8
  certification bindings — no bypass.

## Tests

`test_continuous_ingest` — **53 tests** (47 + 6 H80–H83).

## Status

P328 INTEGRATION_PASS · P329 READY_FOR_REVIEW (all remaining blocked,
documented) · P330 INTEGRATION_PASS · P331 SYNTHETIC_TEST_PASS (+2
real fixes) · P332 INTEGRATION_PASS (app endpoint live-verified;
12-03 final session pending market close — retry queue holds it).
`admitted_records=0`; no merge, no production activation.
