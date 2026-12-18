# P325–P332 — Broker Intelligence Final Qualification

Date: 2026-12-03 · Branch: `agent5/p325-p332-broker-final-qualification`
Base: `d80bf55b` (PR #72) · Research-only: `admitted_records=0`,
`production_activation=false`.

Tool: `tools/p325_p332_broker_final_qualification.py`
(`p325`, `p326-audit`, `p327`, `p328`, `p329`, `verify`).

## P325 — Authoritative broker identity recovery — PARTIAL

New evidence acquired (not previously searched):

| Source | URL | SHA-256 (raw capture) | Content |
|---|---|---|---|
| hamroshare mirror | https://hamroshare.com.np/nepse/brokers | `936be1a8…5ac8cac` | 92 member brokers: number→name, status, TMS code, branches, coverage |
| SEBON | https://www.sebon.gov.np/intermediaries/stock-brokers | `2052c98f…011f160` | licensed broker name list (name-only, no codes) |
| SBAN | https://sban.com.np/our-members/ | `abbff354…1ddb1dd16` | broker association member list (name-only) |

Raw captures preserved under `evidence/raw_p325/`.

Result (`evidence/p325_broker_directory_2026-12-03.json`):
- **92 of 93 floorsheet codes match the current directory** exactly
  (canonical int-string normalization; leading zeros already canonical).
- **Code `501` remains `UNVERIFIED_CODE_ONLY`** — no directory entry
  (dealer/defunct/special code).
- Disposition `CURRENT_DIRECTORY_MATCHED`: current code→name observed
  in a directory snapshot. **No licence effective dates, name-change,
  merger, suspension or closure history is established** — the
  directories are current-state only and NEPSE's official API remains
  JWT-gated. Historical identity for all pre-snapshot dates stays
  `UNVERIFIED_CODE_ONLY`; nothing was inferred retrospectively.

## P326 — Full historical truncation audit — COMPLETE (major finding)

`p326-audit` counted rows for every floorsheet file in all three
sources (kaggle 2,538 / hf 603 / chukul 891 = 4,032 files) and ran
normalized transaction-id multiset diffs on all 698 count-mismatched
overlap dates (of 837 multi-source dates).

**Result — truncation is systematic, not limited to the 32 T22 dates:**

| Verdict (pair comparisons, n=1,169) | Count |
|---|---:|
| `SUBSET_TRUNCATED` (one source's id set is a strict subset) | 676 |
| `PARTIAL_OVERLAP` (bidirectional unique ids) | 287 |
| `ID_SET_EQUAL_DESPITE_COUNT_DIFF` | 206 |

Per-pair breakdown:
- **664 comparisons: kaggle ⊊ chukul** — kaggle is the truncated
  export on ~95% of mismatched overlap dates.
- hf↔chukul: 261 `PARTIAL_OVERLAP` (both directions carry unique ids —
  consistent with different contract-id namespaces and/or genuine
  source differences; retained as restricted), 206
  `ID_SET_EQUAL_DESPITE_COUNT_DIFF` (equal id multisets despite
  differing raw line counts — quoted-newline/header artifacts in the
  fast line counter; parsed multisets identical), 4 subset.
- 8 comparisons hf ⊊ kaggle; 26 kaggle↔chukul partial.

**672 distinct dates have at least one truncated pair.** P324's
32-date T22 finding was the visible tip; the audit shows the kaggle
floorsheet export is broadly incomplete across the whole overlap
window. Implication: P322/P323/P324 aggregates computed on the
*selected-source* population understate broker×symbol activity on
affected dates; corrected rebuilds are only applied where an
independent complete population exists (P324 hf rebuild for T22).
Original datasets preserved untouched; outputs:
`p326_source_completeness_counts` (4,032 rows),
`p326_truncation_diffs` (1,169 pair rows),
`p326_truncation_audit` JSON.

## P327 — Residual reconciliation closure — PARTIAL/BLOCKED_EXTERNAL

`evidence/p327_residual_closure_2026-12-03.json`:
- **6 `GENUINE_UNRESOLVED_SOURCE_DIFFERENCE` dates** carried forward
  in quarantine — not forced to zero.
- **35 T22 field mismatches** enumerated row-level (id-matched but
  field-divergent vs selected source).
- **401 tolerance matches**: reassessed in P324 — real cross-source
  txn differences retained as restricted; 0.1% agreement never treated
  as equality.
- Authoritative rounding/odd-lot/dedup/eligibility policy:
  **BLOCKED_EXTERNAL** — no NEPSE policy document located; 520
  research-tier rows remain quarantined.

## P328 — Verified turnover sidecar integration — see evidence

Agent 8's `canonical_record_turnover_v.csv` hash-verified against the
pinned SHA-256 (`ff578749…b01f1`, 83,534 rows). Broker **sell** leg per
(date,symbol) reconciled against verified security turnover; **buy leg
reported separately and never summed** (double-count guard). P324
corrected rows REPLACE p322 rows on the 32 T22 dates (p322 carries the
truncated kaggle population there). Coverage labelled
`PARTIAL_COVERAGE` (204 symbols). Sidecar hash mismatch → hard fail.
Outputs: `p328_sidecar_reconciliation_{csv,json}`.

## P329 — Broker footprint intelligence — QUALIFIED

`evidence/p329_footprint_qualification_2026-12-03.json`:
- Windows 1D/1W/1M/3M/6M/1Y/2Y present in P323 exact-window exports;
  certified-session windows with expected/available session counts.
- Top buyers/sellers, net accumulation/distribution, participation,
  concentration, streaks — emitted; missing evidence → `null`
  (verified at scanner consumer level in P324 T04).
- Broker rotation: **BLOCKED_EXTERNAL** (no effective-dated
  symbol→sector master). Unusual-pattern diagnostics: streaks +
  concentration only; no manipulation/ownership claims.
- Corrected-history windows: PARTIAL — P324 corrected aggregates cover
  the 32 T22 dates; P326 shows 672 dates carry truncation
  restrictions, so full-history windows remain on the P322/P323
  baseline with per-date completeness flags until corrected
  populations are rebuilt for all affected dates.

## P330 — Scanner and PWA integration — PARTIAL

Real API execution against `nepse-elite-ai-scanner-pro @ bda0c10d`
(uvicorn, local research token; evidence
`p330_scanner_api_execution_2026-12-03.json`):

| Call | Result |
|---|---|
| `POST /v1/research/broker-context` no auth | **401** (perimeter enforced) |
| `broker-context` bearer, real session window | **200** `insufficient_evidence` / `calendar_project_accepted_not_exchange_verified` — server calendar is project-accepted, not exchange-certified; honest fail-closed |
| `broker-leaderboards` bearer | **200** empty descriptive result, `production_eligible=false` |
| `broker-concentration` bearer | **200** `descriptive_only` — genuine evidence: 92 broker rows reconciled to matched turnover `6,692,971,095.05` for 2025-11-26 (hf-corrected T22 population); HHI/top3/top5 computed; `production_eligible=false`, `signals_enabled=false` |

PWA/frontend dashboards: deferred to Agents 2/9 (app-stack owners).

## Controls

- `admitted_records=0` on every artifact; `production_activation=false`.
- No broker identity inference; `501` and all historical identities
  remain unverified.
- P322/P323/P324 outputs preserved immutable.
- $0 budget: no paid services, no new dependencies.

## Remaining external blockers

Effective-dated NEPSE/SEBON broker directory (JWT-gated official API;
current mirrors carry no effective dates) · authoritative
rounding/odd-lot/dedup policy · effective-dated symbol→sector master ·
exchange-certified session calendar (server returns
`project_accepted_not_exchange_verified`) · independent human
review/merge of PRs #41/#61/#72 and this PR.
