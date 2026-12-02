# Agent 11 — P322 Ingestion Independent Acceptance (H34–H79 addendum)

Producer: `jaljala044/Nepse-master-data` PR #55, head `a9b92220`
(CI run 46919843312 — success, per assignment).
QA worktree: detached HEAD at `a9b92220`; implementation untouched.
QA suite: `test_agent11_p322_adversarial.py` (11 tests).
Agent-1 regression suite reproduced: `tools/test_continuous_ingest.py`
— **45 tests, OK** (111s; some live-source probes returned HTTP 401
but suite still green).

## TASK 01 — Mandatory adversarial cases A–J

| Case | Expected | Actual @ a9b92220 | Status |
|---|---|---|---|
| A. Sibling-prefix manifest path escape | rejection | `store_raw("../escape",…)` and `"a/../../b"` write **outside** `raw/` root; no validation of `source`/`day` path components | **FAILED — defect D-P322-01** |
| B. Traversal/symlink outside raw root | rejection | same root cause; resolved path confirmed outside `RAW` (`STG/escape/2026-12-02.json`) | **FAILED — D-P322-01** |
| C. Empty/malformed contract id | restricted/rejected | `RESTRICTED_NO_CONTRACT_ID` disposition; zero contribution | PASS |
| D. Invalid transaction timestamp | chronology blocked | malformed `time` values do not crash; disposition ledger stays reconciled (chronology certification is upstream Agent-7 scope) | PASS (scoped) |
| E. Missing buyer/seller identity | broker eligibility blocked | identity fields participate in dup signature; distinct contractIds with empty buyer/seller remain distinct transactions (no silent merge) | PASS |
| F. Invalid transaction amount | no eligible contribution | non-numeric → `INVALID_TXN_FIELD`; negative → same; qty×rate mismatch >0.01 → `INVALID_TXN_ARITHMETIC`; nonzero sub-tolerance deviation → `RESTRICTED_ROUNDING_REVIEW` (not silently accepted) | PASS |
| G. Conflicting duplicate transaction | entire group quarantined | both conflicting rows → `CONFLICTING_DUPLICATE` (2), `conflict_contracts`=1, excluded from aggregates | PASS |
| H. Per-transaction traceable disposition | every txn dispositioned | `disposition_reconciled` = sum(dispositions) == input_transactions verified on mixed fixture (identical dup, conflict pair, no-cid, malformed) | PASS |
| I. Incremental dry-run | zero filesystem mutation | `run_day(..., sources=[], dry_run=True)` produced no files, no lock | PASS (weak fixture — empty source list; live-source dry-run not exercised) |
| J. Missing certified calendar | stale/unknown coverage | `session_status` for absent date ≠ `CONFIRMED_NON_TRADING` | PASS |

## Defect report — D-P322-01 (to Agent 1)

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
- **Owner:** Agent 1. Implementation freeze preserved — no repair attempted by QA.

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
- **Payload byte/hash verification: BLOCKED_EXTERNAL** — the `raw/` payloads (`nepse_official_today_price`, `yonepse_floorsheet` for these dates) are not present on this machine (`NEPSE_STAGING_ROOT` was Agent-1-local; `data/staging/continuous_ingest` absent in both checkouts; `yonepse_floorsheet_tail` ends 2026-11-27). sha256 values in the artifact cannot be recomputed against original bytes here.
- Security aggregates / duplicate-contract dispositions / source agreement: **NOT_VERIFIED** (require payloads).

## TASK 03 — Integration acceptance

NOT_STARTED this session — ingestion→canonical→application consumers span Agents 5–9 repos; no certified canonical manifests exist (consistent with standing BLOCKED_EXTERNAL on real backtesting). No H73–H79 failures reproduced; none reported to Agent 1.

## Status summary

- Agent-1 suite reproduction: **SYNTHETIC_TEST_PASS** (45/45)
- Adversarial cases C–J: **SYNTHETIC_TEST_PASS**
- Cases A/B: **FAILED — D-P322-01 open, reported**
- Evidence-artifact arithmetic: **INTEGRATION_PASS (internal)**; byte-level **BLOCKED_EXTERNAL**
- TASK 03: **NOT_STARTED / BLOCKED_EXTERNAL**
