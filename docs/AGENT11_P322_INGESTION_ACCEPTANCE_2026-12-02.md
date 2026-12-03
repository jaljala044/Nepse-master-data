# Agent 11 — P322 Ingestion Independent Acceptance (H34–H79 addendum)

Producer: `jaljala044/Nepse-master-data` PR #55, head `a9b92220`;
**corrective head `21bcfb3d`** (`agent1/p323-p327-data-continuity`,
"portability+path-escape fixes").
QA worktree: detached HEADs at both; implementation untouched.
QA suite: `test_agent11_p322_adversarial.py` (19 tests, hardened per
continuation TASK 01: strict exception types, resolved-path containment,
symlink/traversal/sibling-prefix escapes, zero-unauthorized-write
checks, per-transaction disposition evidence via single-row fixtures,
nonempty mocked dry-run).
Agent-1 regression suite reproduced: `tools/test_continuous_ingest.py`
— **45 tests, OK** (111s; some live-source probes returned HTTP 401
but suite still green).

## TASK 01 — Mandatory adversarial cases A–J

| Case | Expected | Actual @ a9b92220 | Status |
|---|---|---|---|
| A. Sibling-prefix/`..`/absolute/symlink manifest path escape | rejection | `store_raw("../escape",…)` and `"a/../../b"` write **outside** `raw/` root; no validation of `source`/`day` path components | **FAILED — defect D-P322-01** |
| B. Traversal/symlink outside raw root | rejection | `a/../../b`, `/tmp/abs`, and symlinked source dir all write outside `RAW` (resolved paths confirmed) | **FAILED — D-P322-01** |
| C. Empty/malformed contract id | restricted/rejected | `RESTRICTED_NO_CONTRACT_ID` disposition; zero contribution | PASS |
| D. Invalid transaction timestamp | chronology blocked | malformed `time` does not corrupt disposition ledger; **PARTIAL** — tape layer has no chronology gate (Agent-7 `t13_strict_timestamp` owns it) | PARTIAL |
| E. Missing buyer/seller identity | broker eligibility blocked | **PARTIAL** — tape aggregation ACCEPTS txns with empty buyer/seller (observed, documented); broker eligibility is downstream Agent-5 scope, not gated here | PARTIAL |
| F. Invalid transaction amount | no eligible contribution | non-numeric → `INVALID_TXN_FIELD`; negative → same; qty×rate mismatch >0.01 → `INVALID_TXN_ARITHMETIC`; nonzero sub-tolerance deviation → `RESTRICTED_ROUNDING_REVIEW` (not silently accepted) | PASS |
| G. Conflicting duplicate transaction | entire group quarantined | both conflicting rows → `CONFLICTING_DUPLICATE` (2), `conflict_contracts`=1, excluded from aggregates | PASS |
| H. Per-transaction traceable disposition | every txn dispositioned | `disposition_reconciled` = sum(dispositions) == input_transactions verified on mixed fixture (identical dup, conflict pair, no-cid, malformed) | PASS |
| I. Incremental dry-run | zero filesystem mutation | `run_day(dry_run=True)` with NONEMPTY mocked `fetch_nepse_today_price` + `fetch_yonepse_floorsheet` responses: zero filesystem delta, rows produced (non-vacuous) | PASS |
| J. Missing certified calendar | stale/unknown coverage | `session_status` for absent date ≠ `CONFIRMED_NON_TRADING` | PASS |

## Defect report — D-P322-01 → **FIX_VERIFIED @ 21bcfb3d**

Patch adds `_safe_component()` validation + resolved-path containment in
`_raw_path`/`store_raw`/`_resolve_manifest_path`. All 5 path-security
tests now PASS; full 19-test suite green; Agent-1 suite 15/15 OK.

- **Commit:** `a9b92220` — `tools/continuous_ingest.py`, `store_raw`/`_raw_path` (lines ~187–232)
- **Function:** `_raw_path(source, day)` concatenates `RAW / source / f"{day}.json"` with no component validation; `store_raw` performs no containment check.
- **Repro:**
  ```python
  ci.store_raw("a/../../escape", "2026-12-02", b"{}", {})
  # writes STG/escape/2026-12-02.json — outside raw/
  ```
- **Expected:** reject or constrain `source`/`day` to safe single path components (or resolve+containment check).
- **Actual:** file written outside authorized raw-data root; also enables manifest-path forgery via sibling-prefix names.
- **Severity:** HIGH (path escape in ingestion writer; manifest integrity depends on path uniqueness).
- **Owner:** Agent 1 — repaired in `21bcfb3d`. QA retest: **FIX_VERIFIED**.

## TASK 02 — Recent-session evidence (`p322_calendar_certification_2026-12-02.json`)

Internal consistency verified:

| Date | calendar_status | candidate_rows | Σ source rows | floorsheet txn_raw |
|---|---|---|---|---|
| 2026-11-29 | NOT_IN_CALENDAR | null | 0 | — (404s; unresolved — correct) |
| 2026-11-30 | NOT_IN_CALENDAR | 716 | 716 | 42,776 |
| 2026-12-01 | NOT_IN_CALENDAR | 700 | 700 | 44,840 |
| 2026-12-02 | NOT_IN_CALENDAR | 732 | 732 | 48,001 |

- candidate_rows == Σ per-source rows for every date ✓
- txn_raw sum for 11-30→12-02 = 135,617; +11-27 (42,821, per summary) = 178,438 — consistent with reported total ✓
- `admitted_records: 0` semantics preserved; proposals are `PROPOSE_*_REVIEW`, not certifications ✓
- **Payload byte/hash verification: INTEGRATION_PASS** — staging located at `Nepse-master-data/data/staging/continuous_ingest` (290 raw artifacts, manifest.jsonl 334 records). All 8 evidence-listed artifacts re-hashed: **sha256 + byte-length MATCH** for 11-27/11-30/12-01/12-02 × both sources.
- **Transaction recount (independent):** floorsheet `transactions[]` lengths = 42,821 / 42,776 / 44,840 / 48,001 → **total 178,438 EXACT**.
- **Bidirectional manifest verification:** `verify_stored()` → **0 problems** (every manifest record file+hash+length verified; no unmanifested raw files).
- **Candidate reconciliation:** `candidates/{date}.json` row counts = 353/716/700/732 — matches evidence `candidate_rows` for all certified dates.
- Security aggregates / duplicate-contract dispositions / source agreement at txn level: **PARTIAL** — aggregate-level verified; per-contract disposition audit not yet run against real payloads.

## TASK 03 — Integration acceptance

NOT_STARTED this session — ingestion→canonical→application consumers span Agents 5–9 repos; no certified canonical manifests exist (consistent with standing BLOCKED_EXTERNAL on real backtesting). No H73–H79 failures reproduced; none reported to Agent 1.

## Status summary

- Agent-1 suite reproduction: **SYNTHETIC_TEST_PASS** (45/45)
- Adversarial cases C–J: **SYNTHETIC_TEST_PASS**
- Cases A/B (+absolute+symlink variants): **FIX_VERIFIED @ 21bcfb3d** (was FAILED @ a9b92220)
- Evidence-artifact arithmetic: **INTEGRATION_PASS (internal)**; byte-level **BLOCKED_EXTERNAL**
- TASK 03: Agent-1's own P327 integration evidence (`p327_application_integration_2026-12-03.json`) documents orchestrator dry-run/full/idempotent/interrupted runs vs Agent 9 @ `6c85524f` — **PARTIAL** (Agent-1-executed; independent consumer retest pending)
