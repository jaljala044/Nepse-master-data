# Market Regime & Risk Intelligence — Methodology v1 (2026-12-01)

All outputs research-only (`admitted_records=0`). Producer:
`tools/agent6_market_regime_engine.py`. Baseline PR #42 @ `6d466cd2`.

## Data eligibility (T01)

- Index observations: only `GEOMETRY_OK` certified keys
  (40,870) minus 3 preserved conflicts feed all calculations.
- Breadth universe: Tier-A verified OHLCV only
  (`verified/ohlcv/daily/ohlcv_verified_*.csv`, 213,051 records,
  `A_VERIFIED_PENDING_RELEASE`). Universe ~200 symbols/session —
  certified subset, NOT the full NEPSE floor.
- No missing value is ever substituted with zero or a neutral score.

## Breadth v1.0 (T02)

Per session on the certified universe:

- advancing / declining / unchanged counts; A/D ratio; A/D cumulative
  line = cumsum(advancing − declining).
- advancing/declining volume = sum of published `volume` on up/down
  days (share-volume semantics as published; NOT turnover NPR).
- % of universe above SMA 20/50/150/200 (min_periods = w/2).
- 52-week NH/NL: close equals symbol's rolling 252-session max/min
  (min_periods=200).
- Breadth thrust: 10-session mean A/D ratio > 1.5 (descriptive rule).
- Breadth divergence: NEPSE 20d return > 0 while A/D-cumulative 20d
  change < 0 → `INDEX_UP_BREADTH_DOWN`.

## Regime v2.0 + health scoring (T03/T04)

Weighted components (weights published, renormalized over available
components only — `score_coverage_weight` reports the covered weight):

| component | weight | score basis |
|---|---|---|
| trend | 0.30 | close vs 50dma band |
| breadth | 0.25 | pct_above_sma50 × 100 |
| turnover | 0.15 | level only — expansion not yet scored |
| volatility | 0.15 | inverse of 20d annualized vol |
| sector_participation | 0.10 | fraction of sectors with RS_3M > 0 |

Regime classes: BULL / ACCUMULATION / MARKUP / SIDEWAYS /
DISTRIBUTION / MARKDOWN / CORRECTION / UNSCORED_INSUFFICIENT_INPUTS.
**ACCUMULATION and DISTRIBUTION are descriptive technical labels —
they are NOT verified institutional activity.**

## Sector rotation intelligence v1.0 (T05)

Per sector-date on eligible index data: returns & RS vs NEPSE at
1W/1M/3M/6M, momentum acceleration (RS_3M − RS_3M shifted 21d),
leadership persistence (fraction of last 63d in top quartile of
trailing-252d RS_3M), rotation transition (1M return rank change),
sector divergence (1M return minus cross-sector median), turnover
share of eligible sector turnover.

## Risk dashboard v1.0 (T06)

Transparent flag rules → count → level (LOW/MODERATE/ELEVATED/HIGH/
SEVERE at 0/1/2/3/≥4 flags):

- DRAWDOWN_GT_20PCT (vs trailing-252d NEPSE high)
- VOLATILITY_EXPANSION (vol20/vol60 ≥ 1.5)
- TURNOVER_CONTRACTION_30PCT (vs 20d mean, floorsheet-scoped total)
- WEAK_BREADTH_PCT50 (pct_above50 < 0.40)
- SECTOR_CONCENTRATION_HHI (sector turnover HHI ≥ 0.25)
- TREND_DETERIORATION (close < 50dma and 50dma declining)

## Exposure rules v1.0 (T07)

RESEARCH_RULES_NOT_ACTIVATED — mapping regime × risk to
AGGRESSIVE_TRADING / SELECTIVE_TRADING / HOLD / CAPITAL_PRESERVATION.
No activation path exists for uncertified data; Agent-2 risk gates
remain authoritative.

## Regime stability (T08)

Descriptive transition counts + switch rate only. Explicitly NOT
statistically validated predictive signals — predictive validation
belongs to Agent-3's backtesting workstream.

## Continuous updates (T09)

Contract in `agent6_market_intelligence_api_v1.json`: incremental
append of new sessions, rolling windows recomputed from full history,
STALENESS rule = newest observation older than 3 calendar sessions.
Agent-9 scheduler consumes; Agent-1 producers feed new verified OHLCV.

## Consumer contract (T10)

Versioned dataset map, decision-date isolation rule, confidence
semantics, consumer rejection tests. No canonical admission.
