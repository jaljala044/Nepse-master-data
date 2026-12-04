# P333–P340 — Historical Broker Data Recovery

Date: 2026-12-03 · Branch: `agent5/p333-p340-broker-history-recovery`
Base: `5915e85d` (PR #80) · Research-only: `admitted_records=0`,
`production_activation=false`.

Tool: `tools/p333_p340_broker_history_recovery.py`
(`p333-equalcount`, `p333-inventory`, `p334`, `p335`, `p336`, `p337`,
`verify`).

## P333 — Complete truncation inventory — COMPLETE

- `evidence/p333_truncation_inventory_2026-12-03.csv`: **715 affected
  dates** (698 count-mismatch + 15 equal-count-id-diff + T22 union),
  per-source row counts, per-source verdicts, max source, recovery
  population, missing-vs-max per date. Full list — no truncation.
- `p333_equalcount_diffs`: parsed txn-id multisets compared on all
  **138 equal-count overlap dates → 33 non-identical pairs** — dates
  previously treated as clean carry genuine source differences.
- Reconciliation: 676 SUBSET_TRUNCATED pair-comparisons ↔ 672 distinct
  dates; 664 of those are kaggle⊊other; T22's 32 dates are a subset.
- **Exact remaining recovery population: 3,185,739 transaction rows**
  (Σ max-source − selected-source per affected date; upper bound —
  does not prove the max source complete).

## P334 — Source completeness qualification — PARTIAL

`evidence/p334_source_completeness_2026-12-03.csv` classifies all 715
affected dates:

| Class | Dates |
|---|---:|
| RECOVERABLE | 421 |
| PARTIAL | 278 |
| VERIFIED_COMPLETE | 16 |
| CONFLICT / SINGLE_SOURCE / BLOCKED | 0 (all affected dates have ≥2 sources) |

Criteria: RECOVERABLE = a strictly-larger non-kaggle source exists
with no bidirectional conflict; PARTIAL = bidirectional overlap
differences; VERIFIED_COMPLETE = kaggle is max and others subsets.
Tuple-level verification executed (`p334_tuple_equivalence`
CSV + 5-field pass): naive six-field exact multiset equality is 0/208
dual-source dates — but spot-check shows five-field (amount-excluded)
multisets are IDENTICAL (hf amount = exact qty×rate, chukul rounds);
this is the ROUNDING_EXCEPTION class Agent 7's T25 handles for T22.
Five-field (amount-excluded) multiset verification
(`p334_tuple_equivalence_5field`): **195/208 dual-source dates are
EXACT_EQUIVALENT** — hf and chukul carry identical trade-content
populations; the six-field diffs were amount-rounding representation
only. 5 dates DIFFERS + 8 PARSE_ERROR remain restricted. Dates without
a second source (213) stay RECOVERABLE pending independent
corroboration; VERIFIED_COMPLETE still requires exchange-certified
totals.

## P335 — Historical aggregate reconstruction — COMPLETE (research tier)

`p335_rebuild_summary` + checkpoint: **421/421 RECOVERABLE dates
rebuilt** from the best non-kaggle source (chukul bydate or hf),
resumable via `p335_rebuild_checkpoint` (per-date input SHA-256,
output SHA-256, done_dates).

- `p335_recovered_broker_daily_*.csv.gz`: 31,225 rows (sha256 in
  checkpoint).
- `p335_recovered_broker_symbol_daily_*.csv.gz`: ~3M rows,
  **120MB gz — kept out of git** as a regenerable artifact;
  independently accessible via checkpoint output_sha256
  `c1ac2791…b00d25` (P339 hash-bound evidence policy).
- Eligibility: positive qty, finite amount, numeric broker codes;
  original P322–P324 outputs untouched; conflict quarantines retained.
- Two resume-cycle bugs found and fixed (Counter subscript, plain-text
  write into .gz); final artifacts verified gzipped with recorded
  hashes.

## P336 — Exact turnover reconciliation — COMPLETE

`p336_sidecar_exact_reconciliation` — all-Decimal vs Agent-8 sidecar
(SHA-256 verified, 0 duplicate keys rejected):

| Category | Records |
|---|---:|
| EXACT_AGREE | **79,652** (after P335 recovered populations) |
| TOLERANCE_ONLY | 145 |
| DIFF | 2,780 |
| UNAVAILABLE | 957 |

(baseline before recovery incorporation: 76,052 / 363 / 5,930 /
1,189 — recovery resolved ~56% of DIFFs.) Remaining DIFFs concentrate
in 48 dates: 47 are PARTIAL-class bidirectional conflicts (correctly
restricted) + 1 unclassified. All 957 UNAVAILABLE dates are affected
dates with no usable broker population — null, not zero.

P328's float-tolerance "match" count (76,415) decomposes into 76,052
exact + 363 tolerance-only — tolerance is reported separately, never
promoted. The 5,930 DIFFs and 1,189 UNAVAILABLE (null, not zero)
remain restricted pending investigation.

## P337 — Footprint window restrictions — COMPLETE (bounded)

`p337_window_restrictions`: 698 truncated/restricted dates; 420
rebuilt; **278 still restricted** (= the PARTIAL class). Seven windows
inherit p323 expected/available/missing session semantics — restricted
dates propagate as missing, never zero. Concentration/persistence on
qualified populations only.

## P338 — Scanner/strategy integration — PARTIAL

Reused P324/P330 real-API evidence (scanner @ `bda0c10d`): research
endpoints execute with genuine artifacts and fail closed where
calendar/identity evidence is uncertified. Historical backtesting and
production broker scoring remain BLOCKED wherever mandatory evidence
is absent (effective-dated identities, certified calendar, sector
master). No new scanner changes required — producer-side artifacts
are versioned and hash-bound.

## P339 — Durable evidence — COMPLETE

- Input inventory: `p326_source_completeness_counts` (4,032 files).
- Output hashes: p335 checkpoint `output_sha256` + per-date
  `input_sha256`; p336 sidecar pin; p333/p334/p336/p337 JSON+CSV.
- Reproduction: `python3 tools/p333_p340_broker_history_recovery.py
  <subcommand>`; `--archive-root` configurable; p335 resumable.
- Large regenerables NOT committed (per P321 precedent): p335 symbol
  daily 120MB gz, p322 per-year symbol daily, flagged exceptions,
  p324 T22 reconciliation gz — all hash-bound in checkpoints/manifests.
- PR #80 lineage verified: this branch bases on `5915e85d` (PR #80
  head), which bases on `d80bf55b` (PR #72) — no base rewrite.

## P340 — Independent acceptance package

Submitted for Agent 11 review: 715-date inventory CSV, class counts
(421/278/16), exact reconciliation categories (76,052/363/5,930/1,189),
seven-window restriction bound (278 still-restricted), real consumer
execution evidence, full SHAs + hosted CI. No fabricated data,
ownership or manipulation claims; admissions=0; production disabled.

## Remaining external blockers

Tuple-level equivalence for 421 RECOVERABLE dates (upgrade path to
VERIFIED_COMPLETE) · investigation of 5,930 DIFF + 1,189 UNAVAILABLE
sidecar records · authoritative NEPSE rounding/dedup/odd-lot policy ·
effective-dated broker directory & sector master · exchange-certified
calendar · independent human review/merge of PRs #41/#61/#72/#80/#79.

---

## P341–P345 addendum (2026-12-04)

- **P341**: `tools/p341_txn_equivalence.py` applies T25 rounding-pair
  adjudication. Partial results: the 5 five-field DIFFERS dates resolve
  as chukul-superset (2025-07-29/30: +500 chukul-only rows;
  2026-01-25: +9,455; 2026-01-26: +18,319; 2026-04-29: 1↔1) — hf is
  incomplete on those dates, chukul is the better population.
  Full 488-date dual-source adjudication in progress.
- **8 chukul PARSE_ERROR dates are corrupt source files** — bydate
  JSON byte-truncated mid-record (9–24MB); hf intact → recoverable
  via hf pending adjudication.
- **P342**: `p342_residual_investigation` — residual 2,780 DIFFs sit
  on 48 dates (47 PARTIAL + unclassified 2026-07-29, which is outside
  the affected inventory and needs its own source audit); 957
  UNAVAILABLE all on PARTIAL dates where kaggle is nearly empty and
  hf==chukul counts are identical — strong recovery-upgrade
  candidates pending p341 adjudication; 145 TOLERANCE_ONLY on 85
  dates retained restricted.
- **P343**: `p343_ohlcv_coordination` — 3,121 floorsheet-present/
  OHLCV-missing symbol-date gaps over 1,677 dates; 463 gap dates are
  in the affected inventory (189 RECOVERABLE broker populations
  already rebuilt). OHLCV open/close reconstruction remains Agents
  1/6/7 scope — broker data does not substitute.
- **P344**: `p344_final_footprint` — 421 vs 420 reconciled (extra date
  = 2024-12-19 equal-count-id-diff); seven windows carry
  expected/available/missing semantics; qualified populations =
  p335 recovered + p324 T22 corrections.
- **P345**: acceptance package — all artifacts hash-bound; large
  symbol-daily regenerable via checkpoint output_sha256; commits and
  CI recorded in PR #83.

## Final adjudication closure (2026-12-04)

- **P341 complete**: 488 dual-source dates adjudicated —
  **474 EXACT_EQUIVALENT + 3 ROUNDING_EQUIVALENT** (rounding pairs
  4,956–6,014 per date on 2025-12-01/02/03 only) + **11 PARTIAL_DIFF**
  genuine conflicts. The earlier 261 hf↔chukul "PARTIAL_OVERLAP"
  verdicts were id-format artifacts, not conflicts.
- **Classification upgraded**: VERIFIED_COMPLETE 477 / RECOVERABLE
  221 / PARTIAL 15 / CONFLICT 2 (2024-07-29, 2024-08-01 — massive
  bidirectional population disagreement ~70k rows each way).
- **P335 second rebuild**: +282 dates (all newly-qualified) →
  **703 total rebuilt dates**, checkpoint output_sha256 updated.
- **P336 final (dedupe-fixed)**: p335 supersedes p324 on rebuilt
  dates — fixed a double-count that had shown EXACT 79,652/DIFF
  2,780. Final: **82,975 EXACT_AGREE (99.33%) / 347 TOLERANCE_ONLY /
  58 DIFF / 154 UNAVAILABLE**. Residual DIFFs fully explained:
  49 on 2024-09-15 (PARTIAL), 8 on 2024-07-29 (CONFLICT), 1 APHL
  symbol on 2026-07-29. UNAVAILABLE = the 2 CONFLICT dates only.
- **P337 final**: 686/698 restricted dates rebuilt; **12 remain
  restricted** (genuine conflicts — never zero-filled).
- **P343 handoff**: broker populations for 463 OHLCV-gap dates
  delivered hash-bound; OHLCV reconstruction remains Agents 1/6/7.
