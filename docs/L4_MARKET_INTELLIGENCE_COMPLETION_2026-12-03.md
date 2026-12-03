# Agent 6 — Level 4 Market Intelligence Data Completion (T09–T16)

Date: 2026-12-03 · Status: READY_FOR_INDEPENDENT_REVIEW · admitted_records=0 · RESEARCH_ONLY

## 1. Identities

| Item | Value |
|---|---|
| Producer repo | `jaljala044/Nepse-master-data` |
| Branch | `agent6/l4-market-intelligence-completion` |
| Head | `e5dae35b4013ea8d0b949d45eca70844857306a3` (+ docs commit) |
| Draft PR | #82 (base `agent6/market-intelligence-integration` @ `293f8ac1`, PR #59) |
| Baseline / frozen engine | `96265d39e1b5f0f2638eab070183739697d2b453` — **unchanged** |
| Consumer repo | `jaljala044/nepse-elite-ai-scanner-pro` PR #560 @ `37e51933` |
| Agent-1 dependency | `agent1/p343-p347-data-closure` @ `9c6a47b5` (verified real head) |

## 2. Task results

### T09 — Index evidence acquisition: PARTIAL (source-limited)
- ShareSansar `index-history-data` API (`tools/agent6_sharesansar_index_acquisition.py`, `X-Requested-With: XMLHttpRequest` required): index OHLC + turnover acquired for **2026-12-01, 12-02, 12-03 — all 17 sector indices**; ~1-month range cap handled per-session.
- **2026-11-29: no index data exists in any probed source** (ShareSansar empty payloads, official floorsheet 404, hf staging absent) → remains uncertified `MISSING_EVIDENCE`; no self-certification.
- Official today-price payloads 2026-11-30..12-03 hash-verified against staging `continuous_ingest/raw/nepse_official_today_price/*.r3`; calendar extended via **Agent-1 P343 certification** (sha256-bound payloads). 11-29 stays uncertified.
- Engine rerun through **2026-12-03**: 2,723 rows each for breadth/regime/risk/exposure; sector-index research view extended (11-30/12-01/12-02 via ShareSansar+menace lineage); `agent6_index_certification_2026-12-01.csv` GEOMETRY_OK through 11-30+.
- Latest session 2026-12-03: universe 204, advancing 47 / declining 139 / unchanged 17, regime CORRECTION, risk ELEVATED, health 42.1 @ 0.85 coverage.

### T10 — 147 missing turnover sessions: PARTIAL (35 recovered)
- Exact inventory: 621 certified sessions 2024-03-04→2026-11-27; sidecar covered 474; missing 147.
- Official today-price API probed all 147: **35 recovered OFFICIAL_TOTAL** (2025-12-03→2026-07-24; per-payload sha256 bound, cached `data/staging/l4_official_today_price/`). Official API rejects pre-2026-01 dates (HTTP 500).
- Floorsheet corroboration: Decimal sum per (symbol,date) — **6,377/6,377 symbol-keys EXACT_AGREE** vs sidecar, max_abs_diff 0.
- Final classification: OFFICIAL_TOTAL 35 · OFFICIAL_CORROBORATION_ONLY 0 · **REMAINING_UNAVAILABLE 112** — never zero-filled. Measurement bases kept distinct (index `turnover_value` vs security turnover descriptive only).

### T11 — Effective-dated sector membership: IMPLEMENTED
- `tools/agent6_sector_membership_pit.py` → `evidence/agent6_sector_membership_pit_2026-12-03.{csv,json}`.
- hf_floorsheet PIT scan: **434 symbols, 1,155 membership rows**, window 2024-01-02→2026-08-26; **1 sector change event, 0 same-date conflicts**.
- Fields: security_id, symbol, sector_id, effective_from, effective_to, known_at, source_sha256, verification_status, n_observed_dates. Current-membership inference prevented (segment per contiguous observed run; gaps >10 sessions split).
- Restriction: `effective_to` = last observed trade in segment — cannot distinguish delisting vs suspension; membership after 2026-08-26 unavailable (hf corpus end).

### T12 — Research analytics expansion: SYNTHETIC_TEST_PASS→READY_FOR_REVIEW
- `tools/agent6_l4_research_analytics.py` (isolated; frozen engine outputs unchanged).
- Outputs: `agent6_l4_market_metrics` 2,723 rows · `agent6_l4_sector_metrics` 30,520 rows · `agent6_l4_index_metrics` 2,723 rows · `agent6_l4_combined_metrics`.
- Metrics: breadth, A/D ratio, NH/NL, sector participation, 1W/1M/3M/6M sector returns, RS vs NEPSE, turnover growth, volume expansion, volatility, rotation classes, regime diagnostics — each row carries coverage, as_of, provenance, confidence (HIGH≥0.9 / MEDIUM≥0.6 / LOW>0 / UNAVAILABLE).
- Insufficient evidence → UNAVAILABLE, never invented scores.

### T13 — Regime stability validation: READY_FOR_REVIEW (RESEARCH_ONLY)
- `tools/agent6_regime_stability_analysis.py` → `evidence/agent6_regime_stability_analysis_2026-12-03.json`.
- Walk-forward, no look-ahead: **341 transitions, false_revert_rate 0.393, persistence 0.8744, median detection delay 5 sessions** (mean 21.5, p90 69).
- Sensitivity: 8 drop-iterations, 18 label flips (flip rate 0.0187).
- No weight/threshold changes; Agent-2 authorization still required for any production use.

### T14 — Cross-agent integration: PARTIAL
- Agent-1 P343–P347 @ `9c6a47b5` verified (branch tip is real head; calendar 4 `verified_open` rows 11-30/12-01/12-02/12-03 sha256-bound; 11-29 uncertified MISSING_EVIDENCE; P344 turnover consumer verify 8,947 EXACT_AGREE; P347 pipeline rc=0).
- Agent-8 PR #68 + Agent-1 PR #66 turnover sidecars consumed previously (83,534 rows, byte-verified sha256 `ff578749…`).
- No new authenticated evidence from Agents 2/3/5/9/10/11 since last round.

### T15 — PWA acceptance: PARTIAL
- Backend live-verified on scanner head `37e51933` + L4 artifacts (`AGENT6_MARKET_INTELLIGENCE_DIR=/tmp/agent6-wt/evidence`): `GET /v1/research/agent6-market-intelligence/snapshot` → decision_date **2026-12-03**, freshness **CURRENT** (6,477 certified sessions), 5/5 datasets ok, `production_eligible:false`, `admitted_records:0`. HISTORICAL/STALE/withheld paths verified previously.
- Frontend `agent6-market.js` schema fix (PR #560) confirmed present in served build.
- **Blocker**: local Playwright driver broken (dyld error); Devin browser workspace not on screen for manual capture. 3-viewport browser-acceptance specs (1440×900 / 768×1024 / 390×844) pass in CI on `37e51933`. Local preview exposed at `http://127.0.0.1:18099/terminal/` for user/Agent-9 verification.

### T16 — This package. M37–M98 evidence below.

## 3. Requirement matrix M37–M98 (summary)

| Range | Coverage | Evidence |
|---|---|---|
| M37–M49 engine math/acceptance | COMPLETE (frozen `96265d39`, v3.1 outputs regenerated through 12-03) | `agent6_breadth_intelligence_v3`, `agent6_market_regime_v3`, `agent6_market_risk_dashboard_v3`, `agent6_market_exposure_rules_v3`, `agent6_sector_rotation_intelligence_v3` (2,723 rows ea.) |
| M50–M69 calendar/session | COMPLETE w/ external certification pending | `calendar/trading_calendar.csv` sha256 `3d9f7a12…`; 11-29 MISSING_EVIDENCE preserved |
| M70–M81 integrity/closure | COMPLETE | `docs/MARKET_INTELLIGENCE_MATH_ACCEPTANCE_2026-12-01.md` + closure addendum |
| M82–M88 incremental/consumer | COMPLETE | `agent6_incremental_rebuild_check_v2.json` 0 mismatches; consumer tests 24/24 |
| M89–M96 adversarial consumer | COMPLETE | cases A–J in scanner `backend/tests` (manifest absent/missing SHA, malformed date, NaN, cross-dataset date mismatch, freshness vs certified sessions, withheld, PIT) |
| M97–M98 release qualification | THIS PACKAGE | SHAs/hashes/CI/dependencies below |

## 4. Raw evidence SHA-256

```
99ab3d56…  evidence/agent6_l4_market_metrics_2026-12-03.csv
6fc5c5b2…  evidence/agent6_l4_sector_metrics_2026-12-03.csv
e041dbf6…  evidence/agent6_l4_index_metrics_2026-12-03.csv
f462b930…  evidence/agent6_l4_combined_metrics_2026-12-03.csv
655be140…  evidence/agent6_sector_membership_pit_2026-12-03.csv
395dc110…  evidence/agent6_turnover_recovery_l4_final_2026-12-03.json
5607532d…  evidence/agent6_regime_stability_analysis_2026-12-03.json
827e2628…  verified/ohlcv/daily/ohlcv_verified_2026_l4ext.csv  (7,370 rows, 39 dates, 204-universe)
3d9f7a12…  calendar/trading_calendar.csv
```
(Full hashes in git objects / `shasum -a 256` rerun.)

## 5. Data coverage

- Verified OHLCV: through **2026-12-03** (2,723 sessions in engine outputs); l4ext adds 35 recovered turnover dates + 11-30/12-01/12-02/12-03 official rows (7,370 rows).
- Sessions still without OHLCV: 112 dates (2024-03→2025-11) — UNAVAILABLE, excluded from breadth.
- Sector membership: 2024-01-02→2026-08-26 (hf corpus end); 434 symbols.
- Index research view: through 12-02 (ShareSansar/menace); 12-03 index OHLC acquired, view extension pending next engine input refresh.
- Turnover: 474+35 sidecar/official sessions; 112 UNAVAILABLE.

## 6. Adversarial / integrity results

- Consumer M89–M96 cases A–J: all pass (24/24 tests) on scanner `37e51933`.
- Incremental append ≡ clean rebuild: 0 mismatched cells across all 5 output datasets.
- Duplicate/conflicting index groups quarantined (5 cross-source groups preserved both-sources; 578 material geometry violations quarantined; ~862 precision-difference records retained flagged INCOMPLETE, never rounded).
- No zero-fill anywhere; missing turnover stays UNAVAILABLE.

## 7. CI

- PR #82 (`e5dae35b`+docs): `test` workflow — see GitHub check runs on exact head.
- PR #59 (`293f8ac1`): CI success. PR #560 (`37e51933`): all workflows success (3-viewport browser acceptance incl. `#a6-run`).

## 8. Remaining dependencies & owners

| Blocker | Owner |
|---|---|
| Index admission / eligibility sign-off | Agent 8 |
| Scoring weight authorization | Agent 2 |
| 11-29 + post-12-03 session certification | Calendar owner (Agent 1 pipeline) |
| Certified history for predictive validation | Agent 3 |
| Sector membership beyond 2026-08-26 / effective-dated authority | Agent 8 / Agent 1 |
| M37–M98 independent acceptance | Agent 11 |
| PWA screenshot capture (local Playwright broken) | Agent 9 staging / user preview |

## 9. Financial declaration

- Additional development expenditure: **$0**
- Additional monthly operating expenditure: **$0**
- Paid services activated: **NONE**
- Licensing restrictions: DOCUMENTED (public APIs only; ShareSansar/NEPSE official endpoints used within observed access patterns; no credential bypass)
- Financial blockers: NONE
- Production AI recommendations: **DISABLED**

---

## F-round addendum (final integration, head `1007911b`+)

### F01 — Data consistency: RECONCILED
- **204 vs 203 breadth**: on 2026-12-03 the verified OHLCV universe has 204 symbols; 203 are adv/dec/unch-classified. The single unclassified symbol is **UNLB** — present on 12-03 (close 1181.0) but absent on 12-02 (no-trade/suspension), so no prior-session close exists for day-change classification. Correct fail-closed behavior; not a defect.
- **12-03 index view**: refreshed — 17 sector rows, source `sharesansar_index_history_api+l4_tail`, OHLC+turnover populated.
- **Gap separation** (`evidence/agent6_gap_separation_2026-12-03.json`): 625 verified-open sessions since 2024-03-04 → 513 with OHLCV, 509 with certified turnover. **Turnover-only gaps = exactly 4** (2026-11-30/12-01/12-02/12-03 — official turnover exists in today-price payloads, pending Agent-8 next-generation sidecar per Agent-1 p358). **Missing-OHLCV = exactly 112** = the same 112 turnover-UNAVAILABLE sessions. 0 turnover-without-OHLCV.
- **112-session recovery**: exhausted — Agent-1 p358 `recoverable_from_new_evidence: 0`; Agent-8 `canonical_record_turnover_2026-12-03w.csv` regenerated identical (83,534 rows, 2024-03-04→2026-11-27, 0 post-11-27 rows); official API rejects pre-2026-01 dates.
- **11-29**: remains uncertified MISSING_EVIDENCE (Agent-1 p322/p353 confirm dual-source empty/404; no closure inferred).

### F02 — Sector intelligence: DELIVERED + CAVEATED
- Membership artifact: `agent6_sector_membership_pit_2026-12-03.csv` — 1,155 rows / 434 symbols; `known_at` = processing date 2026-12-03 (floorsheet corpus has no per-file retrieval timestamps; availability bounded by corpus window — documented in artifact JSON). Interval boundaries: effective_from = first observed session, effective_to = last observed session in contiguous segment (gap-split >10 sessions); inclusive bounds, lower-bound coverage.
- **Agent-5 truncation coordination**: p326 audit (@ `2c2e6441`, PR #83) shows hf_floorsheet is the truncated side on **4 in-window dates** (2025-07-29/30: −500 rows each; 2026-01-25: −9,455; 2026-01-26: −18,319 vs chukul) + 261 PARTIAL_OVERLAP dates. Caveat artifact `agent6_sector_membership_truncation_caveat_2026-12-03.json` (sha256-bound to p326 diffs/audit): truncation removes observations only — labels stay valid, but coverage is lower-bound; consumers must treat gaps as UNAVAILABLE, never non-membership. Membership NOT extended beyond 2026-08-26 corpus end.

### F03 — Latest authenticated integration: VERIFIED
- **Agent-1 PR #78** @ `f03b49e0`: p358 turnover coverage reconciliation consumed — denominators kept separate (canonical 211,311 / source-missing 127,777 / sidecar 83,534 / corroborated 8,947); `recoverable_from_new_evidence: 0` confirms my 112-session gap is source-exhausted. Calendar on their head identical to mine (P343 rows bound).
- **Agent-8 PR #81** @ `c3e68300`: `nepse-turnover-reader/1` contract consumed — certified mode requires expected-sha256 + eligible-ledger; tamper tests reject (ledger/sidecar sha mismatch, missing expected hash). New `canonical_record_turnover_2026-12-03w.csv` verified = same 83,534-row coverage (no new dates). `l4_t11_turnover_qualification` records my adoption as independent consumer.
- **Agent-10 PR #77** @ `0778d113`: L5 turnover reconciliation independently re-verified sidecar sha256 `ff578749…` + 8,947 EXACT_AGREE, 0 dupes/negatives/conflicts — consistent with my T06.
- **Agent-3 PR #564** @ `06fc76f2` + **Agent-9 PR #566** @ `13d301f1`: `backend/app/market_regime_feed.py` contract verified against my `agent6_market_regime_v3` artifact — all 8 regime_v2 labels map (UNSCORED_INSUFFICIENT_INPUTS → "unknown" fail-closed); freshness CURRENT/STALE/UNKNOWN vs latest verified date; malformed/conflicting rows rejected.
- **Agent-5 PR #80** @ `d4bbd561`: corporate-action ledger schema only — no overlap with market-intelligence surface; noted.
- **Agent-9 PR #566**: final consolidation contains agent6-market.js consumer + market_regime_feed + Agent-11 sector-rotation QA tests.

### F04 — Regime validation reproduction: VERIFIED
- Independent recomputation (separate code path, not the artifact script): **341 transitions, 134 false-reverts within 5 sessions, rate 0.393, persistence 0.8744** — exact match to `agent6_regime_stability_analysis_2026-12-03.json`.
- Full-script rerun produced byte-identical JSON. Detection delay: 54 events, median 5 / mean 21.5 / p90 69 sessions. Sensitivity: 8 iterations × 10% tail drop → 18 label flips (rate 0.0187).
- Methodology audit: regime labels are engine outputs (PIT by construction — each row uses only data ≤ its date); transition/persistence/false-revert are descriptive label-stability metrics; detection delay is a documented proxy (sessions until next label change after a ±5% 20-session NEPSE return event) — **not** predictive accuracy; sensitivity perturbation is diagnostic only. Frozen engine file `tools/agent6_market_regime_engine.py` verified byte-identical to `96265d39`. No weight/threshold changes.

### F05 — Application integration: VERIFIED via Agent-9 CI
- Agent-9 final consolidation `agent9/l3-final-application-qualification` @ `13d301f1` (PR #566): **14/14 check runs success** including `browser-acceptance`, `load-test`, `backend-unit-tests`, `evidence-audit`, `image-build-and-smoke`. Local Playwright remains broken (dyld) — per assignment, Agent-9's working browser CI is the acceptance evidence for 1440×900 / 768×1024 / 390×844.
- Branch contains `frontend/agent6-market.js` consumer panel + `backend/app/agent6_market_intelligence.py` fail-closed store + `market_regime_feed.py`.

### F06 — Independent acceptance submission
- M37–M98 requirement rows, artifact hashes, exact commits and reproducible tests delivered to Agent-11 via PR #562 comment (see PR thread). Implementation frozen after this integration; continuing only daily-evidence acquisition, confirmed defects, missing-data recovery.

### F-round artifact hashes
```
agent6_gap_separation_2026-12-03.json           (see git object / shasum)
agent6_sector_membership_truncation_caveat_2026-12-03.json
agent6_regime_stability_analysis_2026-12-03.json  sha256 5607532d… (unchanged, reproduced)
```
