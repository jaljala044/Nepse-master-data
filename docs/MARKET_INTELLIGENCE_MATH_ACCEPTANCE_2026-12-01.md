# Agent-6 Market Intelligence — Final Acceptance Matrix (M45–M69)

Branch `agent6/market-regime-risk-intelligence` · PR #54 ·
baseline `79cdc59e` · engine v3.0 · tests: `test_agent6_math_acceptance.py`
(15) + `test_agent6_final_acceptance.py` (11) — all PASS; 718+ discover OK.

## T01 — market-data mathematics (M59–M64, M67)

| ID | Defect | Resolution | Test |
|---|---|---|---|
| M59 | Duplicate security-date inflation | `load_verified_ohlcv` drops exact dups; conflicting close on same symbol-date **quarantined** (0 found in Tier-A: 212,860 rows in=out) | CASE B/C |
| M60 | Observation-count windows | All DMA/52w windows reindexed to **certified session grid** (`calendar/trading_calendar.csv`, 6,473 verified_open sessions); `rolling(w, min_periods=w)` on sessions — suspended/missing sessions never bridged | CASE A |
| M61 | Conflicting duplicates silent | quarantine + counts in `BREADTH_STATS` | CASE C |
| M62 | Incomplete warmups accepted | turnover contraction requires 20 **certified prior sessions all present** (`TURNOVER_BASELINE_SESSIONS`); vol/drawdown keep obs minimums on session-keyed index | CASE F/G |
| M63 | HHI on missing/thin sectors | HHI = NaN unless ≥3 sectors observed AND ≥50% sector coverage; all-missing → unavailable, never 0 | CASE E |
| M64 | Float turnover aggregation | market turnover summed via `Decimal(str(v))`; per-component availability JSON on every risk row | code + CASE D |
| M67 | Drawdown on partial history | 252-session drawdown requires ≥252 index observations | CASE G |

Zero genuine values preserved (0.0 breadth stays 0.0); unavailable /
incomplete / verified distinguished via `component_availability`,
`UNAVAILABLE`, `INSUFFICIENT` semantics.

## T02 — capital-preservation gates (M65–M66, M68)

`exposure_rule()` v3 — explicit allowlists, fail-closed:

- unknown regime/risk → `NO_TRADE`; invalid coverage (NaN, <0, >1,
  non-numeric) → `CAPITAL_PRESERVATION`
- MARKDOWN → always `CAPITAL_PRESERVATION`
- risk ∈ {SEVERE, HIGH, UNSCORED} → `CAPITAL_PRESERVATION`
- <3 available risk components → `CAPITAL_PRESERVATION`
- AGGRESSIVE requires: BULL + LOW + coverage ≥0.75 + mandatory
  health components (trend AND breadth scored) + ≥3 risk components
- SELECTIVE requires coverage ≥0.50 + mandatory health OK
- exhaustive 8×6 = **48-row decision table** published
  (`agent6_exposure_decision_table_2026-12-01.csv`), every cell tested
- research classification ≠ trading authorization;
  `RESEARCH_RULES_NOT_ACTIVATED` on every row
- proposed weights (sum=1.0) documented pending Agent-2 agreement;
  scanner's eight-component stock weights untouched (separate repo)

## Acceptance cases — expected vs actual

| Case | Expected | Actual | Status |
|---|---|---|---|
| A 200 obs spanning missing sessions | incomplete indicator | elig < universe inside gap window | PASS |
| B duplicate security-date | no inflation | identical universe/advancing | PASS |
| C conflicting duplicates | quarantine | conflict set detected & dropped | PASS |
| D 1/6 risk components, 0 flags | never LOW | UNSCORED_INSUFFICIENT_INPUTS | PASS |
| E all sector turnover missing | HHI unavailable | NaN via coverage gate | PASS |
| F 10 prior turnover obs | contraction unavailable | requires 20 certified sessions | PASS |
| G 100 index obs | no 252-drawdown | requires ≥252 obs | PASS |
| H post-D correction | no earlier-feature consumption | prefix invariant (6,414 dates, 0 mismatches — `agent6_incremental_rebuild_check_v1.json` PASS) | PASS |
| Matrix 1–7 | per spec | all verified in `test_mandatory_matrix_cases` | PASS |

## T03 — integration (M69)

- Producer head: this branch `79cdc59e`+fix commits.
- Agent 1 PR #55 (`cf1ad4d4`): continuous ingestion — calendar coverage
  ends 2026-11-27; later dates NOT assumed trading/non-trading.
- Agent 8 PR #45 (`085ac026`): stock-level cert only — does NOT
  authenticate index observations → `agent6_index_evidence_contract_v1.json`
  defines index-specific requirements; all outputs remain research-only.
- Agent-11 fixtures: `agent6_qa_reference_fixtures_v1.json` (expected
  values + exact commands).
- Incremental vs rebuild: PASS equivalence artifact above.
- Scanner consumers (Agent 2 PR #542/#547, Agent 3 #545, Agent 9 #546,
  Agent 11 #549 — scanner repo): contract v3 + rejection tests
  delivered; live consumer execution **PARTIAL** (contracts not yet
  implemented consumer-side).
- Predictive validation: **BLOCKED_EXTERNAL** (no authenticated
  eligible history).

## Output generations (all preserved)

v1/v2 files unchanged; v3: `agent6_breadth_intelligence_v3`,
`agent6_market_regime_v3`, `agent6_market_risk_dashboard_v3`,
`agent6_market_exposure_rules_v3`, `agent6_exposure_decision_table`,
`agent6_market_intelligence_api_v3`, plus contract/fixtures/check JSONs.

`admitted_records=0` throughout; no production activation.

---

# Closure addendum — M70–M81 (v3.1, head pending)

## T01 integrity closures

| ID | Resolution |
|---|---|
| M70 | `dedup_ohlcv()`: conflict = close OR volume divergence on same security-date → whole group quarantined; stats report groups + rows |
| M71 | `load_eligible_view`: duplicate (date,sector) index groups quarantined before any pivot; `VIEW_STATS` records drops |
| M72 | finite-positive price + nonnegative-turnover validation on view |
| M73 | missing turnover stays NaN → `UNAVAILABLE`, never 0 |
| M74 | sector returns/RS/ranks/turnover-share computed on certified session grid (no missing-session compression) |
| M75 | regime trend (SMA50) & volatility (20-session returns) recomputed from eligible NEPSE index closes — legacy `agent6_market_health_inputs_v2` no longer feeds scores |
| M76 | risk drawdown/vol/trend windows require complete certified-session coverage (`_win_full`) |
| M77 | HHI requires positive finite sector-turnover total + ≥3 sectors + ≥50% coverage; zero/missing → NaN |
| M78/M80/M81 | incremental≡rebuild proven across ALL outputs: `agent6_incremental_rebuild_check_v2.json` — 0 mismatched cells (breadth 2,660 rows, regime/risk/exposure 2,660, rotation 34,580) |
| M79 | exposure defaults fail closed: omitted `risk_components_available` or `mandatory_health_ok` → CAPITAL_PRESERVATION |

CASE A–H all PASS (`test_agent6_final_acceptance.py`, 18 tests).
Reference values preserved: 40/60=66.6667%, coverage 60%, DD −20%,
contraction −30%, MARKDOWN+MODERATE→CAPITAL_PRESERVATION.

## T02 calendar handoff

`agent6_calendar_decision_proposals_v1.json`: 2026-11-30/12-01/12-02
proposed VERIFIED_OPEN candidates per Agent-1 PR#55 @40397bd6
(358/350/366 official observations, 2,148 staged candidates) —
**PROPOSALS ONLY**: raw payloads/hash binding unavailable locally
(Agent-1 staging gitignored) → certification blocked pending Agent-1/
Agent-8 evidence. Weekday span 2026-12-03→23 = MISSING_EVIDENCE_
NOT_YET_DUE (no closure inferred). Calendar owner adjudicates.

## Corrected output counts (v3.1)

breadth 2,719 · regime 2,719 · risk 2,719 · exposure 2,719 ·
rotation 35,347 · decision table 48.
Risk: UNSCORED 872 / LOW 577 / MODERATE 643 / ELEVATED 444 /
HIGH 154 / SEVERE 29. Exposure: CAPITAL_PRESERVATION 1,795 /
HOLD 482 / AGGRESSIVE_RESEARCH_ONLY 270 / SELECTIVE 172.
(Counts legitimately changed — stricter session windows; not
artificially preserved.)

## T03 consumer status

- Producer: this branch; consumer heads recorded (A1 40397bd6,
  A8 085ac026, A3 p171 head, scanner PRs #542/#545/#546/#547/#549).
- API v3.1 contract + rejection tests delivered; live consumer-side
  execution PARTIAL (contracts not implemented consumer-side).
- Index evidence: contract v1 delivered; Agent-8 index-specific
  admission unanswered → all outputs research-only.
- Predictive validation: BLOCKED_EXTERNAL.
- Implementation FROZEN after this commit per assignment.
