# HISTORICAL DATA GAP AUDIT — 2026-12-07

**Project:** NEPSE ELITE AI SCANNER PRO v3.1
**Auditor:** Devin (cross-repository inventory, consolidated gap auditing,
audit automation, recovery-backlog reconciliation)
**Branch:** `devin/p0-cross-repository-historical-gap-audit`
**Audit window:** 2015-01-01 → 2026-11-27 (latest verified_open session in the
qualified calendar; later dates are unresolved, see D15)
**Gates:** `admitted_records=0`, `production=HOLD`, `AI/BUY DISABLED`,
`$0` expenditure. No source file was modified.

---

## 1. Reported populations — reconciliation

| Reported | Verified identity | Status |
|---|---|---|
| 211,311 blocked certification records | `canonical_record_certification_2026-12-05a.csv` (agent8 @49b9e8bf4, sha256 cb77dbfd…) — every row `eligible=BLOCKED` | RECONCILED |
| 127,777 SOURCE_TURNOVER_MISSING | `turnover_evidence` dimension of same ledger; decomposed below | RECONCILED |
| 159,442 HOLD-only extension observations | `nonuniverse_price_histories` population of dedup bundle (77 EQ symbols outside 204-universe; RESEARCH_ONLY/HOLD) | RECONCILED |
| 177,974 distinct price-history keys | `agent6_deduplicated_research_bundle` rows (258 symbols, 2,715 dates) — **all absent from the 211,311 ledger** | RECONCILED |
| 636 restricted floorsheet rows | `agent5_broker_adjudication` flag in `agent6_ohlcv_v2_reconstructed_2026-12-03.csv`: **304 rows on 2024-03-10 + 332 rows on 2024-08-01** (verified by direct count) | RECONCILED |

## 2. D01–D50 task status

| Task | Status | Evidence |
|---|---|---|
| D01 repo inventory | DONE | `inventory_summary.json`; 4 GitHub repos accessible + `nepse-automation` 404 (BLOCKED_EXTERNAL); ~30 local clones/worktrees |
| D02 branches | DONE | `git_worktrees.json`; branch counts per repo in `inventory_summary.json` (master-data >100 branches incl. intmirror mirror) |
| D03 data dirs | DONE | `inventory_summary.json::staging_dirs` (40 staging dirs, ~28 GB) + RAW DATA archive roots |
| D04 file formats | DONE | `historical_source_inventory.csv` (245,254 data-file rows w/ sha256) |
| D05 provenance | DONE (reuse) | `p206_source_coverage_matrix.csv`, `p219_historical_coverage_certification.json` |
| D06 duplicates | DONE (reuse) | storage-audit `inventory.sqlite`: 43,836 dup groups / 302,226 dup files; `held/duplicate_*` in rel-2026-12-05a |
| D07 date ranges | DONE | per-source earliest/latest in `p206_source_file_manifest.csv`; dataset ranges in coverage JSONs |
| D08 row/date/security counts | DONE | ledger 211,311; canonical OHLCV 2,560 dates; dedup 177,974 rows/258 symbols; floorsheet index 208,168 keys; broker 56,957 rows/703 dates |
| D09 corrupted files | DONE | 23 unreadable (agent10_nsverify stubs); chukul 2025-07-27 truncated JSON; 7 malformed floorsheet dates; 4,490 GEOMETRY_FAIL dedup rows |
| D10 source inventory w/ SHA-256 | DONE | `historical_source_inventory.csv` + `SHA256SUMS.txt` |
| D11 qualified calendar | DONE (reuse) | `calendar/trading_calendar.csv` 6,964 rows; statuses verified_open 6,470 / closed 490 / exceptional 3 / project_accepted 1 |
| D12 calendar coverage | DONE | 2,719 verified open sessions 2015→2026-11-27; **calendar ends 2026-11-27 — post-Nov physical data unverified** |
| D13 session types | DONE | `calendar_audit_summary.json::exceptional_sessions` |
| D14 unresolved exceptions | DONE | 7 absent Sun-Thu dates + post-2026-11-27 sessions listed |
| D15 unexplained missing sessions | DONE | `calendar_audit_summary.json::weekday_dates_absent_from_calendar` (7 dates; 2 coincide with known chukul phantom dates) |
| D16 missing floorsheet dates | DONE | **0** verified-open sessions entirely without floorsheet files |
| D17 partial/incomplete dates | DONE | 83 sessions (76 partial + 7 malformed) — `missing_floorsheet_dates.csv` |
| D18 contract numbers | DONE (reuse) | p131 ledger: 36,043 date-prefix mismatches, 3,670 unparseable, 2,557 duplicate pairs (2023-02-16 degenerate = 35,042 extra occurrences) |
| D19 broker numbers | DONE (reuse) | p131 ledger: 36,170 BROKER_CODE_SYNTAX_FAIL rows |
| D20 qty/rate/amount | DONE (reuse) | p131 ledger: 2,912 AMOUNT_ARITHMETIC_MISMATCH, 154 NONPOSITIVE, 152 MALFORMED_NUMERIC |
| D21 cross-source totals | DONE | `floorsheet_cross_source_daily_totals.csv` — 165 dates with >1-source turnover spread >1 NPR (SOURCE_CONFLICT candidates) |
| D22 corrupted/truncated | DONE | chukul 2025-07-27 (JSON parse fails @char 24,326,144; hf+kaggle cover); 7 p207 MALFORMED dates |
| D23 conflicting records | DONE | 1,712 turnover SOURCE_CONFLICT + floorsheet conflict ledgers (reuse) |
| D24 636 restricted rows | DONE | verified count 636 (304+332) — `incomplete_floorsheet_transactions.csv` |
| D25 date-wise gap register | DONE | `floorsheet_gap_register.csv` + `missing_floorsheet_dates.csv` |
| D26 missing OHLCV dates | DONE | 160 canonical-missing open sessions; **0 missing all accessible sources** (150 dedup, 9 srijan-only, 1 overlap) |
| D27–D31 field gaps | DONE | canonical OHLCV: 0 nulls in O/H/L/C/volume across 211,311 records |
| D32 turnover by date/symbol/sec_id | DONE | `missing_turnover_records.csv` 127,777 rows, unique (symbol,date) keys |
| D33 trade counts | DONE | UNAUTHENTICATED — canonical schema carries no n_txn; floorsheet-reconstructed has it for 112 sessions only |
| D34 invalid geometry/dups | DONE | canonical: 0 violations/0 dup keys; dedup: 4,490 GEOMETRY_FAIL flagged SOURCE_CONFLICT |
| D35 lifecycle exclusions | DONE | dedup lifecycle_status + instrument_class columns preserved in register data_quality |
| D36 Agent3/Agent7 reconciliation | DONE | overlay sha256-verified; Agent7 exception registers referenced |
| D37 date-symbol-field registers | DONE | `missing_ohlcv_records.csv` 178,133 rows w/ recovery sources |
| D38–D39 broker daily | DONE | `missing_broker_records.csv` — 703 dates covered 2023-01-01→2026-04-29; 2,016 sessions without broker data |
| D40 broker master/identity | DONE | BLOCKED_EXTERNAL — broker_master 0 rows; 130 codes unmapped; NEPSE/CDSC directory absent |
| D41 index/market totals | DONE | `missing_index_and_sector_data.csv` — market_indices only 195/2,719 sessions |
| D42 sector/sub-index | DONE | sector_history 2,671 dates (52 missing); sector_indices 145 dates; 365 agent6 UNRESOLVED index gaps |
| D43 breadth | DONE | breadth research file covers 2,719 dates (RESEARCH_ONLY, not canonical) |
| D44 corporate actions | DONE | `missing_corporate_action_evidence.csv` — 667 cohort keys/901 events; 196 unmatched (24 nonuniverse symbols); 1,155/1,158 p223 events UNVERIFIED_SOURCE_ONLY |
| D45 PIT/provenance | DONE | point_in_time + ca_clearance + adjusted_series UNVERIFIED ×211,311; eligible=0 |
| D46 canonical vs physical | DONE | ledger vs dedup/srijan/floorsheet indexes reconciled |
| D47 coverage matrices | DONE | `historical_coverage_by_year.csv` (12 rows), `historical_coverage_by_date.csv` (2,719 rows) |
| D48 machine-readable registers | DONE | 8 gap registers + master JSON, all schema-conformant |
| D49 recovery backlog | DONE | `consolidated_data_recovery_backlog.csv` — 15 ranked cohorts |
| D50 commit/evidence/handover | DONE | this branch; see §7 |

## 3. Key findings

1. **Turnover gap fully decomposed.** Of 127,777 SOURCE_TURNOVER_MISSING:
   34,362 have ≥2-source Decimal-exact floorsheet agreement
   (AVAILABLE_NOT_IMPORTED — highest-value recovery cohort),
   88,560 single-source only, 1,712 source conflicts, 3,143 no coverage.
2. **160 verified-open sessions lack canonical OHLCV** — a systematic
   Thursday-dominant gap 2024-03→2026-06 (92/160 Thursdays). All have
   physical research coverage; none are missing from all sources.
3. **177,974 research price-history rows are entirely outside the
   certification ledger** — the structural cause of the CA-196 cohort
   mismatch and the largest single recovery decision (owner/Agent-8).
4. **Floorsheet transaction coverage is near-complete**: 0 sessions
   fully absent; 83 partial/malformed (incl. all 9 most-recent sessions
   2026-11-17→27 covered only by lone yonepse partial files).
5. **Calendar tail unresolved**: qualified calendar ends 2026-11-27;
   physical data extends to ~2026-12-03; 8 candidate sessions pending.
6. **Supplementary series thin**: market index 195/2,719 sessions;
   broker daily only 2023+ (703 dates); broker master empty (external
   dependency); sector history 52 dates short.
7. **Authentication wall unchanged**: ca_clearance, point_in_time and
   adjusted_series UNVERIFIED for all 211,311 records; eligible=0.

## 4. Annual coverage (summary — full detail in CSVs)

| Year | Sessions | FS w/ txn | FS inc/miss | Canon OHLCV dates | Missing turnover recs | Missing broker dates | Missing index dates | CA/auth gaps |
|---|---|---|---|---|---|---|---|---|
| 2015 | 217 | 216 | 1 | 211 | 1,446 | 217 | 217 | 1,446 |
| 2016 | 231 | 225 | 6 | 231 | 2,987 | 231 | 231 | 2,987 |
| 2017 | 230 | 216 | 14 | 230 | 6,888 | 230 | 230 | 6,888 |
| 2018 | 240 | 236 | 4 | 235 | 9,795 | 240 | 240 | 9,795 |
| 2019 | 245 | 242 | 3 | 245 | 13,711 | 245 | 245 | 13,711 |
| 2020 | 184 | 181 | 3 | 182 | 12,204 | 184 | 184 | 12,204 |
| 2021 | 239 | 239 | 0 | 238 | 19,251 | 239 | 239 | 19,251 |
| 2022 | 242 | 242 | 0 | 242 | 23,890 | 242 | 242 | 23,890 |
| 2023 | 227 | 227 | 0 | 227 | 30,346 | 22 | 227 | 30,346 |
| 2024 | 232 | 225 | 7 | 176 | 6,874 | 13 | 232 | 28,344 |
| 2025 | 225 | 225 | 0 | 164 | 0 | 18 | 225 | 27,654 |
| 2026* | 207 | 162 | 45 | 179 | 385 | 135 | 12 | 34,795 |

*2026 partial year through 2026-11-27. Exact dates in
`historical_coverage_by_date.csv` and the gap registers.

## 5. Top recovery cohorts (see backlog CSV for all 15)

1. **34,362 turnover records** — multi-source exact agreement → Agent 8 adjudication.
2. **177,974 dedup rows** — ledger coverage decision → Agent 8/owner (unblocks CA-196).
3. **160 OHLCV dates** — research-covered, not canonical → Agent 7/8.
4. **88,560 single-source turnover** → Agent 3 second-source acquisition.
5. **83 incomplete floorsheet dates** → Agent 3 re-ingest/extend.
6. **1,712 turnover conflicts** → preserved; official arbitration.
7. **636 restricted rows + 12 dates** → Agent 5 adjudication.
8. **2,524 market-index dates** → Agent 6 acquisition.
9. **2,016 broker dates (pre-2023 + tail)** → Agent 5/external.
10. **52 sector dates** → Agent 6.
11. **Calendar extension 2026-11-28→12-07** → Agent 6.
12. **3,143 turnover no-coverage** → Agent 3/external.
13. **211,311 CA clearance** → Agent 4/2.
14. **130 broker identities** → BLOCKED_EXTERNAL.
15. **7 unexplained calendar weekdays** → Agent 6.

## 6. Blockers and unverified sources

- `nepse-automation` repo: GitHub API 404 — inaccessible (BLOCKED_EXTERNAL).
- Broker master / NEPSE-CDSC member directory: not on any disk — external.
- 23 files unreadable in storage-audit (agent10_nsverify stub files).
- Official NEPSE arbitration needed for 1,712 turnover conflicts and
  HRL 2025-07-30 (hf omits 500 transactions).
- Per-entry ZIP content diff bounded (scraper archives) — successor manifest.
- Everything classification `UNAUTHENTICATED`/`BLOCKED_EXTERNAL` is
  explicitly NOT claimed missing.

## 7. Artifacts

- Branch: `devin/p0-cross-repository-historical-gap-audit`
- Tools: `tools/historical_gap_audit/` (7 scripts + run_all.sh)
- Tests: `test_historical_gap_audit.py` (unittest)
- Evidence: `evidence/historical_gap_audit_2026-12-07/` — 13 required
  outputs + supplementary registers + `SHA256SUMS.txt`
