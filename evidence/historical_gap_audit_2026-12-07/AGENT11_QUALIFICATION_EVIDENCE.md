# AGENT 11 — QUALIFICATION EVIDENCE (audit-side)

For: Agent 11 independent qualification of the release candidate.
From: Devin audit, 2026-12-07. Branch
`devin/p0-cross-repository-historical-gap-audit`.

## What this audit verified independently

1. **Population reconciliation** — all five reported populations
   traced to primary artifacts and re-counted where feasible:
   - 211,311 ledger rows (csv re-parsed; dimension counts match
     `canonical_record_certification_summary_2026-12-05a.json`).
   - 127,777 SOURCE_TURNOVER_MISSING (unique (symbol,date) keys
     re-verified; no double counting).
   - 159,442 nonuniverse rows and 177,974 dedup rows (re-counted from
     `agent8_deduplicated_research_history_2026-12-04.csv`).
   - 636 restricted rows (re-counted: 304 @2024-03-10 + 332 @2024-08-01
     via `agent5_broker_adjudication` flag).
2. **Turnover decomposition** — recomputed from the sha256-pinned
   Agent-3 overlay: 34,362 / 88,560 / 1,712 / 3,143 (+8 rounding,
   2 conflicts on the PRESENT side). Matches Agent-3's published
   summary exactly.
3. **Floorsheet coverage** — recomputed from p207 daily coverage vs the
   qualified calendar: 2,636 sessions with transactions, 83
   partial/malformed, 0 fully missing (of 2,719 verified opens).
4. **Canonical OHLCV integrity** — re-scanned all 12 yearly extracts:
   211,311 rows, 2,560 distinct dates, 0 null OHLCV/volume fields,
   0 geometry violations, 0 duplicate (symbol,date) keys.
5. **Calendar** — re-parsed `trading_calendar.csv`: 6,964 rows;
   2,719 verified opens 2015→2026-11-27; 7 unexplained Sun-Thu absences
   listed with dates.
6. **Input integrity** — overlay sha256 verified against pin
   (`4c5e84ec…09b9a`); regression test `test_historical_gap_audit.py`
   enforces schema, vocabulary, population counts and read-only pins.

## What this audit did NOT do

- Did not re-derive Decimal-exact turnover values from staged bytes
  (delegated to Agent-3's verified tooling; overlay hash-pinned).
- Did not admit, promote, merge, or modify any production artifact.
- Did not certify calendar sessions beyond 2026-11-27.

## Known limitations for qualification

- File-level SHA-256 inventory reuses the Agent storage-audit DB
  (scan dated 2026-12-06); files created after that are not covered.
- `nepse-automation` inaccessible (API 404) — classified
  BLOCKED_EXTERNAL, not missing.
- Expected-record counts are left blank where no authoritative
  denominator exists; no completeness percentages fabricated.

## Reproduce

`bash tools/historical_gap_audit/run_all.sh` then
`python3 -m unittest test_historical_gap_audit -v` — see REPRODUCE.md.
