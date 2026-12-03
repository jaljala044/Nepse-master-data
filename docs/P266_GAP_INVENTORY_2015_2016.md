# P266 — 2015–2016 Record-Level Gap Inventory (owner directive P256)

**Status:** inventory built, review-only (`admitted_records=0`)
**Tool:** `tools/p266_gap_inventory_2015_2016.py`
**Evidence:** `evidence/p266_gap_inventory_2015_2016_2026-12-01.{csv,json}`

Repo numbering note: the owner's directive calls this "P256", but repo
P256–P265 were already committed by parallel sessions; this work is
numbered **P266** to keep the canonical sequence unambiguous.

## What this is

An **exact record-level inventory** of every known 2015–2016 exception,
aggregated from committed evidence only. Nothing was recollected, no
verified file was touched, and no counts are estimated — every row traces
to a specific source artifact row.

## Inventory totals: 2,187 gap rows

| Category | Rows | Nature |
|---|---|---|
| `OHLCV_RECONCILIATION_CONFLICT` | 1,352 | symbol×date rows where reconstruction v2 disagrees with official controls (price 1,157 / mixed 55 / close-semantics 130 / volume 10) |
| `FLOORSHEET_PRESENCE_GAP` | 411 | OHLCV gap keys lacking floorsheet coverage; no-trade vs missing unresolved |
| `CONTRACT_ROW_EXCEPTION` | 378 | contract-level rows: 204 amount-arithmetic mismatches, 173 duplicate contract IDs, 1 broker-syntax fail across 30 dates |
| `LIFECYCLE_REVIEW` | 25 | symbols whose lifecycle/first-trade dates fall in or touch 2015–2016 |
| `FS_DATE_MISSING` | 7 | verified-open sessions with zero floorsheet files in any staged source |
| `SESSION_NO_BARS` | 6 | verified-open 2015 sessions with zero OHLCV bars (p198+p157 merged, deduplicated) |
| `SESSION_CALENDAR_CONFLICT` | 2 | 2016-09-03 floorsheet-on-closed-session; 2016-09-04 floorsheet-not-in-calendar |
| `CALENDAR_PHANTOM_DATE` | 3 | chukul phantom bars on non-session dates 2015-02-19, 2015-12-04, 2015-12-25 |
| `SPECIAL_CASE_REFERENCE` | 3 | upstream special cases (SKDBL 2016-04-05, Sept-3 label conflict, Sept-4 110-contract shortfall) |

## The 7 missing floorsheet dates (2015–2016)

`2015-06-01`, `2016-02-21`, `2016-04-05`, `2016-08-08`, `2016-08-09`,
`2016-08-10`, `2016-11-30` — all have OHLCV bars (market open) but zero
transaction tape in kaggle/rajeevpaudel/hf/yonepse/mazinod13/samir/
chukul/nepalstock/wayback. Status `MISSING_ALL_SOURCES`.

## The 6 no-bars sessions (2015)

`2015-02-18`, `2015-02-26`, `2015-05-25`, `2015-07-26`, `2015-12-06`,
`2015-12-27` — calendar-verified open, `HOLD_MISSING_EVIDENCE`.

## Special cases carried as reference rows

- `P266-SPC-2016-04-05-SKDBL` — invalid OHLC + SKDBL→SAPDBL identity
  question; upstream PR #499 open.
- `P266-SPC-2016-09-03` — date-label conflict; upstream PRs #497 merged /
  #500 open; verdict `CONFIRM_PROPOSED_CLOSED`, canonical write needs
  authorization.
- `P266-SPC-2016-09-04` — 110-contract floorsheet shortfall (8,972 unique
  vs 9,082 reported); upstream PRs #500/#525 open.

## Fields per row (directive schema)

`gap_id` (unique `P266-<CAT>-<key>`), `category`, `year`, `trade_date`,
`symbol`, `permanent_identity`, `dataset_type`, `expected_value`,
`actual_value`, `source_file`, `validation_status`,
`reason_missing_or_disputed`, `required_evidence`, `recovery_method`,
`owner` (per agent-coordination mapping), `status`, `evidence_refs`,
`admitted_records=0`.

## Recovery priority encoded

Each row's `recovery_method` follows the directive order: local archives →
repository mirrors → captured responses → public permitted providers →
independent secondary evidence → manual investigation. No paid APIs;
source terms/robots/rate limits respected; unclear permission = stop.

## Tests

`test_p266_gap_inventory.py` — 11 tests: independent recount of every
category straight from source CSVs/JSON (not the tool's counters),
gap-id uniqueness, full field schema, no-estimated-values check,
session-level deduplication (p198∪p157), special-case presence.

## Usage

```
python3 tools/p266_gap_inventory_2015_2016.py run
```
