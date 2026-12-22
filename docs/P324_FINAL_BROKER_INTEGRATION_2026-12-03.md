# P324 — Final Broker Intelligence & Scanner Integration

Date: 2026-12-03 · Methodology: `p324-v1` · Branch:
`agent5/final-broker-intelligence-integration` · Base: PR #61 head
`fe652de9`

Research-only. `admitted_records=0`, `production_activation=false`.
No broker identity inference, no ownership/manipulation claims, no
canonical admission, no merges, no self-approval.

## T01 — Recovered transaction identities (Agent 7 PR #57 @ `a1526f4b`)

### T22 contract-ID transfer reconciliation

Agent 7's T22 artifacts (`evidence/t22_contract_id_transfer/*.csv.gz`,
32 dates 2025-11-26 → 2026-01-29) recover hf floorsheet rows whose
`contract_no` was apostrophe-quoted. P324 intersects every recovered
record with the P322 **selected-source** transaction population
(kaggle for all 32 dates) by normalized contract id, then by full
tuple `(symbol,buyer,seller,qty,rate,amount)`:

| Population | Count |
|---|---:|
| recovered normalized contract records | 2,405,047 |
| DIRECT chukul-corroborated | 2,388,779 |
| CONFLICT (id present, fields differ) | 16,268 |
| timestamped / untimestamped | 2,313,342 / 91,705 |
| in selected source (id match) | 2,181,803 |
| field mismatches on id match | **35** |
| **MISSING_FROM_SELECTED** | **223,244** |

**Critical finding — kaggle truncation.** 223,244 transactions
present in hf+chukul are absent from the kaggle files P322 selected.
Worst dates: 2026-01-12 (59,632 missing of 78,808), 2026-01-07
(41,974/72,474), 2025-12-15 (30,622/56,122). Missing rows span 361
symbols and all 91 buyer codes — genuine broad omissions, not
odd-lot artifacts. Missing transactions are DIRECT-corroborated
against chukul (independent NEPSE-API lineage).

CONFLICT-corroborated records (16,268) are quarantined and cannot
contribute to turnover, net buying/selling, participation,
concentration or accumulation scores — enforced in
`t01-agg` via `QUARANTINED_CROSS_SOURCE_CONFLICT`.

### Corrected aggregates (regenerated, not preserved)

`t01-agg` re-parses the complete hf population for all 32 dates with
quote-stripped contract ids and P322 eligibility/duplicate rules:

- `p324_t22_corrected_symbol_daily_*.csv.gz` — broker×symbol×date
  (research + verified tiers), 837,890 corrected rows across 30 dates
  (23,373 pairs new vs P322, 60,417 value-changed)
- `p324_t22_corrected_broker_daily_*.csv` — broker×date
- `p324_t22_aggregate_deltas_*.json` — per-date delta accounting
- Buy-turnover == sell-turnover verified on **32/32 dates, 0
  mismatches** after regeneration.

### 4,443 FAIL_TXN_GT_UNIQUE resolution

Agent 7's OHLCV-level heuristic (txn_count > unique contract ids) was
resolved at contract level for all 4,443 symbol-day rows
(`p324_dup_contract_resolution_*`):

- `RESOLVED_IDENTICAL_DUPLICATES`: 163 (excess rows are byte-identical
  duplicates — keep-first is correct)
- `RESOLVED_CONFLICT_QUARANTINE`: 4,280 (conflicting groups
  quarantined wholesale per P322 policy)
- `STILL_UNRESOLVED`: **0**

## T02 — B12–B19 acceptance (cases A–L)

19 adversarial regression tests in `test_p324_final_broker_integration.py`
cover every mandatory case: duplicate broker-date disposition, conflicting
broker-symbol-date quarantine, uncertified-session exclusion,
missing-session window semantics (missing ≠ zero), known-inactivity vs
missing-evidence distinction, leading-zero/scientific/fractional
identifier handling, malformed/nonfinite quantity rejection, missing
reference turnover (NO_RECON not zero), extreme-value exact arithmetic
(1e12-scale near-cancellation), future-dated exclusion, incomplete
coverage restrictions, and comparison accounting (denominator +
mismatch count + max deviation).

## T03 — Residual source-difference classification

`p324_residual_txn_classification_*` re-parses all 851
DIFF_SAME_LINEAGE dates at transaction level against alternate
sources (kaggle/hf/chukul multiset diffs) with per-date evidence
counts and per-source hash pins. All 851 dates classified:

| Category | Dates |
|---|---:|
| CROSS_SOURCE_TXN_DIFFERENCE | 684 |
| ELIGIBILITY_EXCLUSIONS | 96 |
| ODD_LOT_DIFFERENCES | 65 |
| GENUINE_UNRESOLVED_SOURCE_DIFFERENCE | **6** |

P323's 404 tolerance-based gross matches were reassessed at
transaction level: 401 carry genuine cross-source transaction
differences (agreement within 0.1% is NOT exact equality — retained
as restricted, not promoted), 2 eligibility-exclusion, 1 odd-lot.
Only 6 dates remain genuinely unresolved; residuals were not forced
to zero.

## T04 — Scanner integration (consumer: scanner @ `bda0c10d`)

- Genuine party-grain fixture: `p324_scanner_party_fixture_5session_*`
  — 787,790 buyer/seller observations, 5 sessions, 369 symbols, all
  `identity_status=unmapped`, `broker_entity_id=null`.
- Executed `broker_footprint_features` on the genuine fixture
  (`p324_scanner_integration_evidence_*`): every window reports
  `insufficient_identity_coverage_or_history`, `score=null`,
  `window_complete` correct (1D/1W complete, longer windows
  incomplete). `broker_participation_summary`: 100% unverified rows.
- Weight-10% component: score=None → weight excluded from composite
  denominator (coverage-aware `score_scan`), never neutral-filled.
- PWA/dashboard validation and endpoint testing require the running
  app stack — deferred to Agents 2/9; contract + fixtures delivered.

## T05 — Canonical handoff

`p324_canonical_handoff_*`: executed a real
`reconcile_broker_batch` import attempt (scanner @ `bda0c10d`) with
5,000 genuine corrected rows → **0 accepted, 5,001 quarantined**
(`unverified_broker_identity`, `source_rights_not_approved`,
`source_payload_hash_mismatch`, `missing_verified_session_finality`).
Fail-closed verified end-to-end; nothing admitted to scanner memory.

## Deliverables

- `tools/p324_final_broker_integration.py` (t01-t22, t01-dups,
  t01-agg, t03, t04-fixture, t05-handoff, verify)
- `test_p324_final_broker_integration.py` — 19 tests
- Evidence: t22 reconciliation ledger (33MB gz, regenerable from
  pinned PR #57 @ `a1526f4b` + pinned source files), missing-
  transactions ledger, date summary, dup resolution, corrected
  aggregates, residual classification, scanner integration +
  canonical handoff JSON
- `docs/P324_FINAL_BROKER_INTEGRATION_2026-12-03.md`

## Remaining external dependencies

- Effective-dated NEPSE/SEBON broker directory (all 93 codes remain
  `UNVERIFIED_CODE_ONLY`; scanner verified-tier stays empty until
  authenticated mappings exist)
- Authoritative rounding/dedup policy (520 research-tier rows)
- Effective-dated symbol→sector master (sector rotation unsupported)
- Agent 1 PR #60 44-session recovery consumption for residual dates
- Independent human review of draft PRs #41/#61/#(this)
