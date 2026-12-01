# P306 — Field-Level Historical Data Eligibility and Recovery Handoff

Generated: 2026-12-01 · Branch: `p306/field-level-eligibility` · Base: PR #25 (`48061409`) + merged `origin/p301/p305-release-blockers` (P296–P305 chronology/PIT/CA/broker work)

`admitted_records=0` · `production_activation=false` · `backtest_eligibility=false` · `training_eligibility=false`

## Task statuses

| Task | Status | Result |
|---|---|---|
| T01 Coordinate P296–P300 | DONE | Reused `tools/p296_chronology_ohlcv.py` v3 outputs, `p297`–`p300` evidence, and P305 release decision. No competing pipeline created. |
| T02 Field-level eligibility | DONE | 9,464 field rows (1,352 gaps × 7 fields) in `evidence/p306_field_level_eligibility_2026-12-01.{csv,json}` |
| T03 Research capability mapping | DONE | See below |
| T04 14 consensus candidates | DONE | `evidence/p306_consensus_review_package_2026-12-01.{csv,json}` — all 14 gap-level `INDEPENDENT_SECONDARY_CONSENSUS` gaps plus the 111 field-level consensus verdicts on chronology-held gaps (127 field rows, 69 gap records), each with original/proposed values, lineage, semantics, adjustment basis, rejection conditions |
| T05 Rounding policy handoff | DONE | See "Reviewer decision packages" |
| T06 Duplicate policy handoff | DONE | See "Reviewer decision packages" |
| T07 Targeted evidence recovery | DONE | See "Targeted recovery findings" — no new independent evidence found; searches were targeted, not recollection |
| T08 Machine-readable handoff | DONE | `p306_field_level_eligibility_2026-12-01.json` `per_gap` export: gap IDs, eligible/held fields, evidence quality, chronology status, lineage, adjustment basis, restrictions, authorization |
| T09 Tests | DONE | `test_p306_field_level_eligibility.py` — 9 tests, all pass |
| T10 Continuous execution | DONE | No remaining unowned executable master-data task; stopped at external-evidence/authorization boundary |

## Field-level eligibility results (1,352 P301 conflict records)

| Eligibility | Field rows | Meaning |
|---|---:|---|
| `ELIGIBLE_RESEARCH_SINGLE_SOURCE` | 6,575 | Order-independent fields (high/low/volume/turnover/txn_count) not conflicted on that gap row; single-lineage kaggle floorsheet tape; **not** independently verified |
| `ELIGIBLE_RESEARCH_SECONDARY_CONSENSUS` | 115 | Conflicted field resolved to research tier by secondary consensus (chukul-control+srijan or floorsheet+srijan); proposed value recorded; not canonical |
| `ELIGIBLE_RESEARCH_RECONCILED` | 34 | `INTERNALLY_RECONCILED` verdicts; internally consistent only |
| `ELIGIBLE_RESEARCH_CONDITIONAL_DUPLICATE_POLICY` | 36 | volume/turnover/txn_count on symbol-dates containing reproduced duplicate contracts; once-vs-twice pending authorized dedup policy |
| `HOLD_CHRONOLOGY_UNRESOLVED` | 2,574 | All open (1,352) + non-semantics close (1,222) rows: kaggle FILE_ORDER_ONLY, contract IDs not verified execution order (P286) |
| `HOLD_CLOSE_SEMANTICS_EXTERNAL_EVIDENCE` | 130 | `close_semantics_difference` rows: last-trade vs official-close vs vendor convention unresolved; official definition not staged |
| `HOLD_CONFLICT_UNRESOLVED` / `HOLD_DEPENDENT_ON_VOLUME` | 0 / 0 | Every conflicted non-open/close field received a P301 verdict; turnover inherits volume only where volume held (none unresolved after verdicts) |

Every gap record retains ≥1 HOLD field (open and/or close) → **no record is fully eligible**; partial field eligibility cannot satisfy complete-record or strategy-specific requirements (enforced by test).

Broker-field eligibility: **NOT_ELIGIBLE** — P303 produced a snapshot-only SEBON broker list (49 brokers, 9 page hashes) with no effective-dated mapping to NEPSE broker codes.

## T03 — Research capability mapping

| Analytical requirement | Possible on eligible fields? | Disabled requirements |
|---|---|---|
| Price trends / returns / relative strength | **NO** for gap records — requires close (or open); all close/open HOLD | Any indicator consuming open/close on the 1,352 conflicted symbol-dates |
| Volatility (high-low range) | **YES, research-tier** — high/low eligible single-source/consensus where not conflicted | Volatility estimators needing close-to-close returns |
| Volume analysis | **YES, research-tier** — volume eligible except conflicted-without-verdict rows and dup-conditional rows | VWAP/turnover-per-trade needing txn-level tape; volume on `HOLD_CONFLICT`/dup-pending rows |
| Turnover analysis | **YES, research-tier** with dup caveat | Turnover on dup-affected symbol-dates until dedup policy authorized |
| Transaction-count / broker activity | txn_count research-tier (dup-conditional); **broker fields NOT eligible** (no effective-dated broker code master, P303) | Any broker-level attribution, broker concentration, Wyckoff/VSA effort-vs-result at broker granularity |
| Wyckoff / Minervini / VSA / SMC / ICT | **PARTIAL/NO** — these require close-series, trend structure, and often broker/order-flow inputs; all need open/close which are HOLD on gap records | All remain disabled for the 1,352 conflicted symbol-dates pending chronology resolution or official controls |

Rule enforced: indicators requiring unavailable inputs (close, broker identity, verified chronology) must stay disabled; no indicator may treat `ELIGIBLE_RESEARCH_*` as verified data.

## T05 — Rounding policy handoff (204 exceptions, reused from P270/P301 — no re-verification)

Package: `evidence/p301_amount_rounding_decision_package_2026-12-01.{json,csv}` (KEEP_QUARANTINED).

Questions an independent reviewer must decide:

1. Does NEPSE/kaggle floorsheet `Amount` use integer-rupee rounding, 0.1 precision, or exact `qty×rate`? Observed diffs are all sub-unit (0.02–0.50) across ~30 files in 2015/2016.
2. Is the source precision documented anywhere authoritative (exchange spec, vendor docs)? If unavailable, exceptions stay quarantined — no tolerance may be invented.
3. Should `qty×rate≈amount` validation adopt a documented rounding rule, and if so what epsilon and what rounding mode (half-up, banker's, truncation)?
4. Do the 204 rows share a per-file or per-year pattern that identifies the emitter's rounding convention?

Source amounts remain unchanged; no rounding correction applied.

## T06 — Duplicate policy handoff (173 contracts, reused from P270/P301)

Package: `evidence/p301_duplicate_contract_impact_2026-12-01.{json,csv}` (PRESERVE_ALL_ROWS).

Consequences of counting once vs twice (per contract, noncanonical comparison only):

- `txn_count` inflated by exactly 1 per duplicate (173 total across affected symbol-dates).
- `volume`/`turnover` inflated by the duplicated row's qty/amount (per-row deltas recorded, e.g. AHPC 2015-01-29: +500 qty / +184,500 amount).
- All duplicated rows are **byte-identical** (same contract ID, same line values) → consistent with source double-emission, not two executions.
- Affected symbol-dates now flagged `ELIGIBLE_RESEARCH_CONDITIONAL_DUPLICATE_POLICY` for volume/turnover/txn_count in the P306 ledger.

Reviewer must decide: (a) is double-emission a documented kaggle artifact; (b) is dedup-by-identical-row an authorized policy; (c) if yes, does dedup apply before or after OHLCV aggregation. **No automatic deduplication applied**; all original rows preserved.

## T07 — Targeted recovery findings (no recollection; targeted checks only)

| Evidence need | Result |
|---|---|
| Official close-price definitions | NOT staged locally for 2015–2016. `close_semantics_difference` (130 rows) stays `EXTERNAL_EVIDENCE_UNAVAILABLE`. |
| Execution-order semantics | P286 established contract IDs/file order are not verified chronology; no ordering-spec document found in staged sources. chukul/hf transaction IDs are monotonic only for 2023+/2024+ coverage — irrelevant to 2015–16. |
| Historical daily market summaries | `nepse_historical_floorsheet` covers 2015 (216 files) / 2016 (223 files): **SHA-256 byte-identical to kaggle on 348/351 conflict dates** (3 dates absent from both; covered by rajeevpaudel in v3). Same lineage — not independent. |
| Corporate-action ex-dates | P302 ledger (merged): 80 suspects reconciled against official company-news evidence — 62 OFFICIAL_NEWS_CORROBORATED, 16 no-news-in-window, 2 nearby-review; **0 ex-dates extracted, 0 adjustment factors inferred**; 18 unresolved events. `adjustment_basis` remains `UNRESOLVED_NO_EXDATE_EVIDENCE` on all P306 rows. |
| Transaction amount precision | See T05 — no authoritative rounding rule staged. |
| Duplicate-contract handling | See T06 — byte-identical double-emission confirmed; no vendor documentation staged. |
| ibliss/nepse-data-complete | Previously adjudicated (CE6): same lineage as aabishkar2, 74/74 identical — not independent. Not re-fetched. |
| chukul transaction floorsheets | `chukul_floorsheet/bydate` coverage begins 2023-01-01 — unavailable for the 2015–16 conflict period. The P301 "chukul control" is derived OHLCV (`verified/ohlcv/daily`), not transaction tape. |
| Broker identity | P303: SEBON snapshot only, no code mapping/effective dates. |

**Conclusion:** no materially new or previously unexplored local source can supply official close definitions, execution order, independent 2015–16 transaction tape, CA ex-dates, amount precision rules, or dedup policy. All remaining gaps are externally blocked or await independent authorization.

## Machine-readable handoff (T08)

`evidence/p306_field_level_eligibility_2026-12-01.json`:

- `per_gap[]`: gap_id, trade_date, symbol, `eligible_fields`, `held_fields` (field:status pairs), for scanner/backtest consumers.
- `broker_field_eligibility`: NOT_ELIGIBLE note.
- `authorization`: `RESEARCH_ONLY_REQUIRES_RELEASE_GATE_AND_INDEPENDENT_APPROVAL`.
- `admitted_records: 0`, `production_activation: false`, `backtest_eligibility: false`, `training_eligibility: false`.

Consumers must treat `ELIGIBLE_RESEARCH_*` as research-tier only; complete-record and strategy-specific requirements still fail closed on HOLD fields.

## Changed files

- `tools/p306_field_level_eligibility.py` (new)
- `test_p306_field_level_eligibility.py` (new, 9 tests)
- `docs/P306_FIELD_LEVEL_ELIGIBILITY_2026-12-01.md` (this file)
- `evidence/p306_field_level_eligibility_2026-12-01.{csv,json}`
- `evidence/p306_consensus_review_package_2026-12-01.{csv,json}`
- Merge of `origin/p301/p305-release-blockers` (P296–P305 artifacts, preserved unmodified)

## Verification

- `python3 tools/p306_field_level_eligibility.py` → 1,352 gaps / 9,464 field rows
- `python3 -m unittest test_p306_field_level_eligibility` → 9 tests OK
- Exact-head hosted CI: see PR checks.
