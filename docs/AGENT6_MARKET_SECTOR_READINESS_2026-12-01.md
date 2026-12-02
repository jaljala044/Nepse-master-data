# Agent-6 — Market & Sector Data Readiness (2026-12-01)

Baseline: PR #42 head `c75d5153`. Scope: T01–T10 market/sector readiness.
Existing artifacts reused and audited — **no competing correction pipeline**,
`admitted_records=0`, research-only.

## Artifact audit (existing verified/ outputs)

| Artifact | Rows | Coverage | Lineage |
|---|---|---|---|
| `verified/sector/sector_history.csv` | 55,153 | 1997-07-20 → 2026-08-26 | hf_indices (NEPSE-published sub-indices republished) |
| `verified/sector/sector_data_daily.csv` | 1,559 | 2026 only | YONEPSE + SocrateAI |
| `verified/market_sentiment/market_breadth_daily.csv` | 3,152 | 2012-01-03 → 2026-11-27 | verified OHLCV prev-close comparison |
| `verified/market_sentiment/market_summary_daily.csv` | 195 | 2026-01-01 → 2026-11-20 | published market summary + tape reconcile |
| `sector_rotation_weekly/monthly` | 12,466 / 2,948 | period-keyed, no look-ahead | derived from sector_history |

## New deliverables

1. **`agent6_market_turnover_daily_2015_2026.csv`** — floorsheet-scoped
   daily turnover = Σ over symbols of Σ `Amount` over unique `Transact.No`
   (dedup rule validated 98.7% against published per-symbol turnover in the
   P266 recovery). 2,538 sessions 2015-01-01 → 2026-04-29.
   Coverage classes: `FULL_TAPE` 1,087 · `PARTIAL_FILE_SYMBOLS_LT_80PCT_MEDIAN`
   146 (post-2021 truncated mirror files, e.g. 2026-02-12 has 98 vs ~340
   symbols) · `PARTIAL_ERA_PRE2021_LOWER_BOUND` 1,305.
   **Scope caveat (measured)**: cross-check vs published 2026 market
   summaries shows floorsheet turnover runs ~5% below published totals on
   clean files and up to 82% below on partial files — the floorsheet
   universe excludes non-floor instruments. This series is an
   equity-floor turnover feature, **not** total-market turnover; published
   totals remain `market_summary_daily` (2026 only).

2. **`agent6_sector_symbol_map_snapshot_2026-12-01.csv`** — sector→symbol
   map from `menace_full/data/sector.json`, every row flagged
   `effective_dating=NONE_POINT_IN_TIME_SNAPSHOT` with an explicit
   no-retrospective-use warning. `lifecycle_verified` flag joins against
   `p217_security_identity_master.csv` lifecycle_evidence_status (Agent-3
   identity evidence). **For Agent 5**: this is a snapshot, not an
   effective-dated mapping — retrospective sector attribution requires
   effective-dated evidence that does not yet exist locally.

3. **`agent6_market_sector_handoff_v1.json`** — versioned handoff:
   Agent 2 gets audited artifact paths + the new turnover series;
   Agent 5 gets the flagged sector map; eligibility restrictions listed.

## Coverage & known gaps (T08 restrictions)

- Floorsheet turnover pre-2021 = **lower bound**; post-2021 = equity-floor
  scope only (~5% under published total-market turnover; non-floor
  instruments excluded). 146 post-2021 files flagged PARTIAL_FILE.
- `sector_data_daily` and `market_summary_daily` cover **2026 only**;
  earlier market turnover supplied by the floorsheet-dedup series.
- **No effective-dated sector membership history exists** in any local
  source — sector.json is present-day only.
- Official NEPSE index endpoints return 401/empty pre-2025-11 (established
  in earlier work) — sector_history stays hf_indices-lineage secondary.
- Breadth `advance_pct` denominator = symbols with consecutive-day closes;
  early-era coverage is thin (<10 symbols/day in 2015).
- Sector rotation returns are raw price-index returns — no dividend/CA
  adjustment (consistent with raw-basis dataset; Agent-4 CA caveat applies).

## Acquisition update (same-day, T01–T12 assignment)

- **`agent6_sector_index_acquired_2026-12-01.csv`** — 1,396 genuinely new
  index records from `menace_full` (NEPSE-history-API lineage, overlap-
  calibrated vs hf_indices: 39,485 joined rows, median rel diff 0, 136
  >1% mostly Trading Index). 884 NEW_TAIL (2026-08-27→2026-11-27 beyond
  hf coverage) + 512 SOURCE_GAP_BACKFILL. Every row carries source file
  SHA-256.
- **`agent6_market_summary_official_2025_2026.csv`** — 229 official
  nepalstock market-summary rows (2025-11-27→2026-11-27); unavailable
  fields (advancers/decliners/unchanged/mcap) preserved empty.
- **`agent6_market_health_inputs_2026-12-01.csv`** — 6,420 point-in-time
  rows for Agent 2 (index close, 20d vol, breadth, A/D, turnover w/
  official-vs-floorsheet-scope columns).
- Turnover classes renamed: `FLOORSHEET_SCOPE_*` (FULL_TAPE removed —
  unsupported); every row now binds `source_file_sha256` + explicit
  `scope=FLOORSHEET_EQUITY_UNIVERSE_NOT_TOTAL_MARKET`.

## Remaining blockers

- Effective-dated sector membership: needs NEPSE classification history or
  reconstructed membership evidence (Agent-3 dependency).
- Official index feed authentication (Salter token) for T01/T02 upgrade.
- Pre-2021 floorsheet completeness verification for turnover lower bounds.
