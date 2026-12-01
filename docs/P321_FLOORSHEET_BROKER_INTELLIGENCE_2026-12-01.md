# P321 — Floorsheet recovery status + broker intelligence readiness

Stamp: `2026-12-01` · Branch: `p321/floorsheet-broker-intelligence`
Stacked on P309 (`88722d39`, PR #37). Research-only:
`admitted_records=0`, `production_activation=false`,
`backtest/training_eligibility=false`.

## Mandatory exclusion check — completed work skipped

| Task | Disposition | Evidence |
|---|---|---|
| T01 missing floorsheet recovery (7 dates) | **COMPLETED_PREVIOUSLY — SKIPPED** | P267 (`8c0f1a5`, PR #18): all 7 dates NOT_FOUND after ~45k-file scan; P268/P269/P270 follow-ups; research-branch P267 re-dispositioned 6 RECOVERED/7 PARTIAL. Remaining recovery needs external providers (yonepse/hf/official) — no new accessible local source exists. |
| T02 empty source recovery (P320's 31) | **COMPLETED_PREVIOUSLY — SKIPPED (deduplicated)** | The 31 empty in-scope sources are the same header-only placeholder files P267 dispositioned (7 dates × ~4 lineage sources, `floorsheet_file_validation.csv` row_count=0). Verified: no new qualifying transaction data in scope. |
| T03 contract exception resolution | **BLOCKED_EXTERNAL** | P270 revalidated all 378 (204 amount / 173 dup / 1 syntax); P301 packages KEEP_QUARANTINED/PRESERVE_ALL_ROWS; P312 hardened pipeline. Resolution needs authoritative NEPSE rounding rule + dedup policy — not inventable. P321 independently reproduces exactly 173 dup rows + 204 rounding-tolerance rows, cross-validating P270. |
| T04 broker identity mapping | **BLOCKED_EXTERNAL** | P199/P249: 130 codes observed, 0 verified identities; `broker_master_rows=0`; needs NEPSE member directory / CDSC register — not staged anywhere. P321 exports carry `UNVERIFIED_CODE_ONLY`. |
| T05 transaction eligibility | **DONE (this PR)** | `eligibility()` per-row flags below |
| T06 broker buy/sell reconciliation | **DONE** | 438/438 dates reconciled, 0 mismatches |
| T07 broker analytics | **DONE (supported subset)** | Windows + participation + streaks; sector rotation NOT_SUPPORTED (no symbol→sector master) |
| T08 application-ready exports | **DONE** | Manifest + 4 CSVs, provenance + coverage + restrictions |
| T09 feature availability | **DONE** | Per-date availability file; missing dates restrict only themselves |
| T10 delivery | **DONE** | This PR |

## Executable work — kaggle floorsheet contract tape 2015–2016

Source: `data/staging/kaggle_floorsheet/NEPSE_data/{2015,2016}` —
439 per-date contract files (Buyer/Seller broker codes, qty, rate,
amount, transact_no). **1,551,969 transaction rows** processed.

### T05 eligibility flags (per transaction)

`AMOUNT_EXACT` (1,551,765) · `AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY`
(204, sub-unit diffs ≤0.5 — same set P270/P301 quarantined) ·
`DUPLICATE_CONTRACT_ROW` (173 — identical count to P270) ·
`SELLER_CODE_SYNTAX` (1,480 ineligible, e.g. LBL non-numeric codes) ·
`AMOUNT_MISMATCH` 0 · `DATE_MISMATCH` 0 · missing symbol/qty/rate/id 0.

Eligible rows: **1,550,489**; ineligible: 1,480.

### T06 reconciliation

Per date: Σ buy qty == Σ sell qty AND Σ buy turnover == Σ sell turnover
on **all 438 trading days, 0 mismatches** (every transaction contributes
equal qty/amount to one buyer and one seller by construction; verified,
not assumed — computed from row-level data). Per-broker `net_qty` sums
to zero per date (regression-tested). Duplicates excluded from aggregates
(`duplicate_row=true` rows skipped), counted separately (173).

### T07 analytics (50 broker codes observed)

`p321_broker_window_analytics_2026-12-01.csv` — per broker ×
{1D,1W,1M,3M,6M,1Y,2Y}: net turnover, participation % vs market turnover,
active days, plus net-buy/sell streak → ACCUMULATION/DISTRIBUTION/FLAT.
Anchor: last session 2016-12-29. `p321_broker_daily_aggregates` —
21,471 broker×date rows. Concentration (1M top5/top10 share) in manifest.
**Sector rotation NOT_SUPPORTED**: no symbol→sector master staged —
documented, not fabricated. No manipulation classification made.

### T09 availability scoping

`p321_date_availability_2026-12-01.csv` (446 rows): the 7 FS-missing
dates marked `MISSING_FLOORSHEET_ALL_SOURCES` with restriction notes;
the 6 SESSION_NO_BARS dates marked PRESENT-with-note (floorsheet exists,
OHLCV absent). Missing dates affect only their own windows — all other
438 sessions carry full broker analytics.

## Exports (versioned, manifest-pinned)

- `p321_broker_export_manifest_2026-12-01.json` — 439 input file SHA-256s,
  coverage, validation counts, restrictions, eligibility flags
- `p321_broker_daily_aggregates_2026-12-01.csv` (2.0 MB)
- `p321_broker_window_analytics_2026-12-01.csv` (50 brokers × 7 windows)
- `p321_date_availability_2026-12-01.csv`
- `p321_transaction_flagged_exceptions_2026-12-01.csv` (1,857 rows) —
  the full 1.55M-row tape is deterministically regenerable from the
  pinned input hashes (`python3 tools/p321_floorsheet_broker_intelligence.py run`);
  only flagged exceptions committed to keep the repo reviewable.

## Remaining hard blockers

1. NEPSE member/broker directory (effective-dated) → T04 identity.
2. Authoritative amount-rounding rule + duplicate policy → T03.
3. External floorsheet evidence for the 7 dates → T01/T02.
4. Symbol→sector master → sector-level broker rotation.
5. Independent human review + release-gate signature for any admission.

## Files

- `tools/p321_floorsheet_broker_intelligence.py` (`run`/`validate`)
- `test_p321_floorsheet_broker_intelligence.py` (13 tests)
- `evidence/p321_*` (5 artifacts above)
