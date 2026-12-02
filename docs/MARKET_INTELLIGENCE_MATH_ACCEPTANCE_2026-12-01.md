# Agent-6 Mathematical Acceptance — Defect Resolution Matrix

Branch `agent6/market-regime-risk-intelligence` · baseline `74a5d00f`
· engine `tools/agent6_market_regime_engine.py` v2.1 ·
acceptance tests `test_agent6_math_acceptance.py` (15 tests).

## M45–M53 — engine mathematics

| ID | Defect (v1) | Resolution | Evidence |
|---|---|---|---|
| M45 | Full-history ranking leakage | `rotation_transition` now uses per-date cross-sectional percentile ranks (`rank(axis=1)`); rank_lag shifted 21 sessions per sector — no future rows can alter a date's rank | `cross_sectional_rank()`, CASE E test |
| M46 | Warmup relaxation (`min_periods=w//2`) | strict `min_periods=w` for all DMAs; 252-high/low `min_periods=252` | CASE C tests |
| M47 | Breadth denominator = all symbols | `pct_above*` = above_n / eligible_n where eligible = complete warmup; `dma{w}_coverage` reported per session | CASE B test (40/60 = 66.67%) |
| M48 | Zero breadth coerced via `or`-fallbacks | explicit `None` checks in `regime_classify()`; 0.0 stays 0.0 | CASE D test |
| M49 | `leadership_persist`/quantile warmup relaxed | `min_periods=252` for q75, `min_periods=63` for persistence | engine v2 |
| M50 | Missing volume zero-filled | volume kept NaN; adv/dec volume sums `min_count=1`; `volume_observed`/`volume_missing` per session | adversarial test |
| M51 | Regime weights summed to 0.95 | corrected proposed set sums to exactly 1.0 (asserted at import); pending Agent-2 sign-off | CASE F test |
| M52 | Turnover/volatility components scored on partial evidence | turnover marked `UNAVAILABLE_LEVEL_ONLY` (excluded from score); volatility requires availability=OK | regime_v2 v2.1 |
| M53 | No information-availability timestamps | every component carries `confidence` + `coverage`; regime rows carry `regime_basis` (TREND_BREADTH/TREND_ONLY); API contract v2 documents decision-date isolation | `agent6_market_intelligence_api_v2.json` |

## M54–M56 — risk & exposure gates

| ID | Defect (v1) | Resolution | Evidence |
|---|---|---|---|
| M54 | All-unavailable inputs → LOW | `components_available` counted per row; `risk_level()` returns UNSCORED_INSUFFICIENT_INPUTS when 0 components had data | CASE A(T02) test |
| M55 | Market turnover included benchmark overlap | turnover total excludes ALL benchmark indices; sector HHI on non-overlapping sectors only | risk_dashboard v2 |
| M56 | Turnover baseline included current obs; UNSCORED regime could reach SELECTIVE | baseline = prior 20 sessions excluding current (`iloc[:-1]`); UNSCORED regime/risk → CAPITAL_PRESERVATION; AGGRESSIVE requires coverage ≥0.75, SELECTIVE ≥0.50 | CASE B/C/E(T02) tests |

## Acceptance cases — expected vs actual

| Case | Expected | Actual | Status |
|---|---|---|---|
| A future-data isolation | prefix features unchanged after appending future rows | breadth prefix invariant under extreme future append; sector ranks identical on common dates | PASS (synthetic) |
| B breadth denominator | 40/60 = 66.6667%, coverage 60% | pct_above50 = 0.6667, dma50_coverage = 0.60 | PASS |
| C warmup | 199 obs ↛ SMA200; 251 obs ↛ 252-high | both all-NaN through real pipeline | PASS |
| D zero breadth | 0.0 never → 50/100 | pct=0.0 preserved; regime uses explicit None | PASS |
| E sector ranking | 10%/5%/−2% rank A>B>C at same timestamp; future rows don't change ranks | cross-sectional rank order [A,B,C]; extended frame identical on common dates | PASS |
| F health weights | weights = 100%; missing reduces coverage; incomplete ≠ aggressive | weights sum 1.0 (assert); coverage-weighted score; AGGRESSIVE gated at ≥0.75 | PASS |
| T02-A all risk inputs unavailable | UNSCORED, never LOW | `risk_level([],0)` = UNSCORED_INSUFFICIENT_INPUTS | PASS |
| T02-B UNSCORED regime | NO_TRADE/CAPITAL_PRESERVATION | CAPITAL_PRESERVATION | PASS |
| T02-C HHI 50/50 | 0.5 | 0.5 | PASS |
| T02-D drawdown 3000→2400 | −20% | −0.20 | PASS |
| T02-E turnover 10bn→7bn | −30%, current excluded | −0.30, baseline excludes current | PASS |

## Integration status (T03)

- Agent 8 authenticated eligibility: `p257_canonical_eligibility.csv`
  is record-level OHLCV admission evidence — all sampled rows REJECT/
  HOLD pending release gate. It does NOT cover index/sector series.
  Tier-A OHLCV therefore remains `RESEARCH_ONLY_TIER_A_NOT_AGENT8_
  AUTHENTICATED` — explicitly not promoted.
- Agent 2 weight sign-off: proposed v2.1 weights pending; v1 0.95-sum
  defect resolved by construction.
- Agent 3 predictive validation: BLOCKED_EXTERNAL (no certified
  eligible history).
- Agent 5 broker/turnover: sector broker participation remains
  UNAVAILABLE (no effective-dated membership).
- Agent 9 scheduling: incremental contract in API v2 (staleness >3
  sessions).
- Scanner/release consumers: contract-level rejection tests in
  `test_agent6_math_acceptance.py` + API v2 `consumer_rejections`;
  live scanner-repo consumer execution PARTIAL (separate repo,
  contract not yet implemented there).

## Preserved generations

v1 outputs (`*_2026-12-01.csv` without `_v2`) retained unchanged;
v2 outputs carry `_v2` suffix. `admitted_records=0` throughout.
