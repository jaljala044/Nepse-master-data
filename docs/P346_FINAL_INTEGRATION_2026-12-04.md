# P346 — Final Broker Data Integration (2026-12-04)

Methodology `p346-v1`. Builds on frozen P333–P345 recovery
(PR #83). Research-only: `admitted_records: 0`,
`production_activation: false`. Dual-source agreement is NOT
exchange-certified completeness.

Tool: `tools/p346_final_integration.py`
(`repro`, `tolerance`, `windows`, `handoffs`).

## 1. Reproducibility — VERIFIED

`evidence/p346_reproducibility_2026-12-04.json`:

- Both p335 output SHA-256s match the rebuild checkpoint
  (`broker_daily 81a1cac5…`, `symbol_daily c0982a4d…`).
- All **703/703** per-date input SHA-256s re-verified against the
  source archive files — 0 mismatches, 0 unresolvable.
- Deterministic 26-date stratified sample rebuilt row-for-row from
  raw floorsheet sources: broker aggregates AND broker×symbol
  aggregates **exact** on every sampled date.
- Full reproduction command:
  `python3 tools/p333_p340_broker_history_recovery.py p335
  --archive-root <staging>` resumes from
  `p335_rebuild_checkpoint_2026-12-03.json`; output hashes must
  equal the checkpoint `output_sha256` block.

## 2. Archive access for Agent 11

`p335_recovered_broker_symbol_daily_2026-12-03.csv.gz`
(225,700,478 bytes, sha256 `c0982a4d…fb89844`) exceeds git
practicality and is distributed as a **GitHub release asset**
(tag `p335-symbol-daily-archive`) on this repository, together with
a manifest JSON. The hash-bound checkpoint in git remains the
authoritative binding; the release asset is the access path.
`p335_recovered_broker_daily` (31k rows) is committed in git.

## 3. Tolerance-only reconciliation

`p346_tolerance_only_reconciliation_2026-12-04.json` +
`p346_tolerance_only_detail_2026-12-04.csv` (347 records, 13 dates):

- 339 NEAR_ZERO (<1% of band), 3 MID, 5 BAND_EDGE (>50% of band).
- Max relative delta 0.0906% — inside the max(1.00, 0.1%) band by
  construction; buy leg == sell leg on all 347.
- Interpretation: consistent with amount-rounding/odd-lot boundary
  effects vs the Agent-8 sidecar; **not promoted to exact** — no
  authoritative rounding policy exists. The 5 band-edge records are
  the residual adjudication candidates.

## 4. Restricted-date propagation — CONFIRMED (with correction)

`p346_restricted_window_matrix_2026-12-04.json`. The 12 unresolved
affected dates (10 PARTIAL + 2 CONFLICT, no qualified population)
are **excluded from both broker and market series**, so they
surface as `missing_source_dates` in every window whose
expected-session span covers them:

| Window | Expected sessions | Unresolved missing in window | Partial-rebuilt in window |
|---|---|---|---|
| 1D | 1 | 0 | 0 |
| 1W | 5 | 0 | 0 |
| 1M | 18 | 0 | 0 |
| 3M | 51 | 0 | 0 |
| 6M | 115 | 0 | 0 |
| 1Y | 228 | 0 | 3 |
| 2Y | 454 | 2 | 5 |

(Only 2025-02-11 and 2025-06-24 fall inside the 731-day 2Y span;
older unresolved dates predate it.) Prior p323 windows **silently
included** truncated p322 aggregates on 11 of these dates — the
p346 regeneration corrects that. 5 PARTIAL-class dates rebuilt from
the adjudicated chukul-superset are present-but-flagged.

## 5. Seven-window regeneration + validation

`p346_broker_window_exact_2026-12-04.csv` — 93 brokers × 7 windows,
anchor `2026-11-27`, `EXACT_INTEGER_MICRO`, methodology `p346-v1`,
same schema as p323 for consumer compatibility.

`p346_window_validation_2026-12-04.json`:

- Qualified sessions 2,700+; independent prefix-free recomputation
  on a broker sample: **0 mismatches** across all 7 windows.
- Restricted propagation: **0 failures** — every unresolved date
  inside a window's expected span appears in
  `missing_source_dates` for all 93 brokers.
- Participation: 0 out-of-bounds (>100% or <0) across 651
  broker-window cells.
- Completeness: 526 COMPLETE / 93 MISSING_SOURCE_SESSIONS (2Y) /
  20 PARTIAL_BROKER_INACTIVE / 12 NO_BROKER_ACTIVITY.
- Per-symbol validation delegated to p336 qualified-population
  reconciliation (82,975 EXACT_AGREE of 83,534 sidecar records);
  buy/sell legs never summed; average price = turnover/qty exact.

## 6. Consumer handoffs

- `p346_agent8_bundle_handoff_2026-12-04.json` — 23 hash-bound
  payload candidates for `agent8/l4-canonical-release-integration`;
  fills the bundle schema's "broker_aggregates producer
  unavailable" restriction at research tier; eligibility stays 0.
- `p346_agent9_integration_handoff_2026-12-04.json` — consumer
  contract for `nepse-elite-ai-scanner-pro`
  (`agent9/l3-final-application-qualification`): CSV schemas,
  code-only identity rule (insufficient_identity_coverage, score
  null — never neutral), restriction propagation semantics.

## Remaining honest restrictions

- 12 unresolved affected dates carry no qualified population.
- 5 PARTIAL-rebuilt dates are present-but-flagged (superset
  adjudicated, completeness unproven).
- 501 broker code remains UNVERIFIED_CODE_ONLY; no effective-dated
  identity mappings exist.
- VERIFIED_COMPLETE is dual-source equivalence, not exchange
  certification.
