# Agent-6 market intelligence — consumer integration report (2026-12-02)

Frozen engine: `96265d39e1b5f0f2638eab070183739697d2b453` (unchanged).
Integration branch: `agent6/market-intelligence-integration`.

## T01 — Scanner consumer (INTEGRATION_PASS, research-only)

Consumer repo: `jaljala044/nepse-elite-ai-scanner-pro`, branch
`agent6/market-intelligence-consumer-integration` @ `c4116ea5`,
rebased onto Agent-9 integration head `84bbf89c` (PR #546); includes
a one-line CI fix for a pre-existing load-test script defect on the
base branch (status-code strings were summed as ints). Exact-head CI:
17/17 checks success.

- `backend/app/agent6_market_intelligence.py` — fail-closed artifact
  store: SHA-256 manifest binding, required-column/key checks,
  duplicate-key quarantine, numeric range + semantic validation
  (impossible `components_available`, LOW risk with <3 components,
  AGGRESSIVE without RESEARCH_ONLY label, unexpected activation).
- Endpoints: `GET /v1/research/agent6-market-intelligence` (status),
  `GET /v1/research/agent6-market-intelligence/snapshot`
  (`decision_date`/`as_of` PIT cutoff, freshness/staleness).
- Executed against real artifacts (`AGENT6_MARKET_INTELLIGENCE_DIR`
  → producer `evidence/`): latest decision 2026-11-27 →
  CORRECTION / ELEVATED / HOLD_RESEARCH_ONLY / health 44.0 @0.85
  coverage / A/D 0.247 / 13 sectors. PIT isolation verified
  (2026-06-01 → UNSCORED_INSUFFICIENT_INPUTS).
- 14 adversarial tests (`tests.test_agent6_market_intelligence`)
  cover M82–M88. `GET /v1/market-health` production stub correctly
  remains `insufficient_evidence` — research artifacts cannot
  authorize production recommendations.

## T02 — Index eligibility package (READY_FOR_AGENT8_REVIEW)

`tools/agent6_index_eligibility_package.py` →
`evidence/agent6_index_eligibility_package_2026-12-02.json` +
3 inventories over 43,620 records (research view + sharesansar +
menace-acquired, hf per-date payload hashes bound):

- ELIGIBLE_CANDIDATE: 0 — global gaps (availability timestamps,
  effective-dated membership, index methodology) prevent self-eligibility.
- INCOMPLETE: 42,170
- QUARANTINED: 1,450 (5 conflicting (date,sector) groups incl.
  sharesansar-vs-hf divergences; 1,440 OHLC geometry violations —
  mostly sub-0.01 close-vs-low/high breaches in hf_indices).

Not self-authenticated; Agent-8 index admission contract still
unanswered → all outputs research-only.

## T03 — Calendar (PROPOSALS_ONLY)

`evidence/agent6_calendar_decision_proposals_v2.json` binds Agent-1
P322 evidence (`a9b92220`/`6e3ec5ea`, PR #55, artifact sha256
`e7a0d3f9…`): 2026-11-30/12-01/12-02 dual-source corroborated
(358/350/366 rows, per-payload SHA-256) → PROPOSE_OPEN_REVIEW;
2026-11-29 dual-source empty/404 → PROPOSE_NON_TRADING_REVIEW;
2026-12-03+ MISSING_EVIDENCE_NOT_YET_DUE. No certification; calendar
unchanged → no engine rebuild (nothing valid to add).

## T04 — Regime research validation (RESEARCH_ONLY)

`tools/agent6_regime_research_validation.py` →
`evidence/agent6_regime_research_validation_v1.json`.
Chronological 70/30 dev/holdout; forward 5/20/60/120-session index
returns + adverse excursions on verified session grid.
Headline (all-sample): BULL +14.2%/120s (n=743), DISTRIBUTION
−5.9%/120s (n=14), SIDEWAYS −1.2%/120s (n=181); transition rate
0.125/session. Small-n regimes reported with counts; descriptive
only — predictive validation BLOCKED_EXTERNAL (Agent-3).

## T05 — M82–M88 acceptance

Mapped to scanner consumer tests (missing rows/columns, duplicate
keys, malformed booleans/activation, impossible component counts,
stale artifacts, missing availability, actual consumption, PIT
isolation). Incremental-append≡clean-rebuild already proven
(`agent6_incremental_rebuild_check_v2.json`, 0 mismatches, all
outputs); truncated-input rebuild doubles as interruption-recovery
evidence; stale-calendar handling via freshness flags + certified
calendar only.

## Producer/consumer SHAs

- Producer engine: `96265d39` (frozen) · artifacts manifest
  `evidence/agent6_artifact_manifest.json` @ `24e5d872`
- Consumer: scanner-pro `c4116ea5` on `84bbf89c` (PR #546 head)
- Agent heads: A1 `6e3ec5ea` (PR#55) · A8 `3167343c` (PR#45) ·
  A3 `b9c93a73` (PR#545) · A9 `73dbba6e` (PR#546) · A11 `d81368ae`
  (QA) · A10 `5ad5c2f7`

## Blockers

- Agent-8 index-specific admission: unanswered → research-only.
- Agent-2 market-health weight sign-off: pending.
- Calendar owner certification of proposed sessions: pending.
- Predictive validation: BLOCKED_EXTERNAL (Agent-3 certified data).
- Effective-dated sector membership: no authoritative source.

---

# Certification round addendum (2026-12-03, head d73d5807)

- **T01 index recovery**: eligibility package v2 — 43,620 records →
  0 ELIGIBLE_CANDIDATE / 43,031 INCOMPLETE / 11 QUARANTINED_CONFLICT /
  578 QUARANTINED_GEOMETRY / 0 nonpositive. Geometry violations
  subclassified: ~862 precision-level (≤0.1% of close, retained flagged
  in INCOMPLETE — never rounded into validity) vs 578 material
  quarantined; ShareSansar zero high/low reclassified missing→INCOMPLETE.
  5 conflicting (date,sector) groups preserved both-sources.
  Publication timestamps, effective-dated membership and index
  methodology remain unavailable → no self-eligibility.
- **T02 calendar**: Agent-1 PR #58 @ `21bcfb3d` consumed; consumer-
  verified SHA-256 of raw payloads matches cert JSON for
  2026-11-30/12-01/12-02 (358/350/366 dual-source rows). 2026-11-29
  payloads verified absent locally. 2026-12-03 partial-day (48 official
  rows + floorsheet 404) → MISSING_EVIDENCE. trading_calendar.csv
  identical → proposals v3 only, NO rebuild (nothing valid added).
  44 recovered sessions are floorsheet candidates inside certified
  sessions (Agent-7 chronology scope).
- **T03 M89–M96**: consumer hardened — mandatory manifest + per-dataset
  sha256 pins, invalid-date rejection, NaN/malformed mandatory numeric
  rejection, cross-dataset decision-date consistency, freshness vs
  certified sessions (CURRENT/HISTORICAL/STALE/UNKNOWN), exposure↔risk
  contradiction withheld, PIT provenance block. 24 consumer tests pass
  incl. 10 new A–J cases.
- **T04 validation v2**: non-overlapping stride=h sampling, partition
  purge/embargo, dispersion/MFE/MAE/max-DD, unconditional-benchmark
  excess, 0–100bps cost sensitivity, dev/holdout. RESEARCH_ONLY;
  predictive validation BLOCKED_EXTERNAL.
- **T05 PWA**: `frontend/agent6-market.js` + v31 card — health/regime/
  risk/exposure/A-D breadth tiles, sector RS heatmap, dataset status,
  freshness badges, withheld warnings, historical date picker;
  responsive 1440/768/390; e2e spec asserts live status update.
  Consumer branch rebased onto Agent-9 `8f77d6fe` → head `98841376`.
- Financial declaration: $0 dev / $0 monthly / no paid services /
  production AI recommendations DISABLED.
