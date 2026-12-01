# Agent-6 — Independent OHLCV evidence recovery for P307-unresolved fields

Stamp: `2026-12-01` · Branch: `agent6/ohlcv-evidence-recovery` · Base: PR #33
(`ec5492f`, `p311/verified-value-recovery`)

Research-only. `admitted_records=0`, `production_activation=false`.

## Scope after Agent-1 sync (T01)

P301 adjudicated 1,352 `OHLCV_RECONCILIATION_CONFLICT` gaps; P307 corrected
all 1,352 records on ≥2 published lineages and left these fields
`UNRESOLVED_SINGLE_SOURCE`:

| Field | Unresolved | Root cause |
|---|---:|---|
| open | 258 | G_CHUKUL vs G_SRIJAN disagree; floorsheet barred (chronology) |
| close | 179 | same split; close semantics undecided |
| turnover | 130 | floorsheet-tape vs published disagreement |
| txn_count | 1,352 | floorsheet-only by nature |

Target inventory confirmed: top-10 securities (NBL 213, SHPC 157, KMCDB 153,
LLBS 153, NLG 151, AHPC 142, FMDBL 141, SKBBL 141, NMB 115, API 105 field-rows;
1,059 symbol-dates) + 13 remaining = 397 symbol-dates with open/close/turnover
unresolved, 567 field-rows.

## New evidence recovered (T03–T10)

### 1. Floorsheet close tape — `close_tape_maxid` (NEW derivation)

Rate of the contract with the **maximum `Transact.No`** per symbol-date.
Contract serials are execution-assigned, so max-serial ≈ last trade ≈
official close. This is an order-independent extreme — **not** a chronology
inference from file order.

Calibration on p307-CORRECTED closes (2015–2016, both published groups in
agreement): **1,160/1,167 = 99.4%** concordance.

Result on unresolved closes: **172/179 → `FLOORSHEET_CORROBORATES_SRIJAN_ONLY`**
— the exchange contract tape agrees with the srijan-lineage published close
and dissents from chukul. Residuals: 5 `NO_FLOORSHEET_DATA` (2016-03-16/21 —
kaggle files absent), 2 `FLOORSHEET_THIRD_VALUE` (BARUN 2016-09-04 fs=410 vs
chukul=409; SHINE 2016-12-01 fs=408 vs chukul=402/srijan=400).

### 2. Floorsheet turnover dedup — `turnover_dedup` (NEW derivation)

Σ`Amount` over **unique `Transact.No`** per symbol-date. The 130 unresolved
turnovers were duplicate-contract inflation: recon v2 sums raw rows, while
published turnover counts each contract once.

Calibration: published turnover = dedup ΣAmount on **1,196/1,212 = 98.7%** of
corrected records (raw-sum convention also 98.7% — dup rows are rare
overall).

Match rule: `abs(diff) ≤ 10 or rel ≤ 0.05%` — noise bound ≤8 observed on
~1e8 values; genuine conflicts are ≥0.29% relative (bimodal, clean
separation).

Result: **119/130 → `ALL_PUBLISHED_MATCH_DEDUP_TURNOVER`** (srijan value
confirmed by exchange tape). Residuals: **11 `NO_PUBLISHED_MATCHES`** —
floorsheet tape genuinely incomplete/thin on 2015-07-27 (AHPC/LLBS/NLG/NBL,
3–15 contracts each) and 2016-08-01 clusters plus NBL 2016-04-28/05-25;
srijan values retained single-source. NLG 2016-09-04 has no published
turnover at all (dedup value emitted as floorsheet-only evidence).

### 3. Open — remains blocked (T08)

- min-contract-ID rate ≠ open: **25/1,087 = 2.3%** concordance — rejected.
- file-order last rate ≠ open (3.5%); file order is approximately but not
  verified reverse-chronological.
- All 257 unresolved opens stay `BLOCKED_NO_VERIFIED_CHRONOLOGY`. Official
  NEPSE open prices do not exist before ~2025-12 in accessible endpoints.
  Per T08, no reconstruction from unordered floorsheets was performed.

### 4. txn_count — remains single-source

ShareHub `trades` field tested as candidate trade-count: matches floorsheet
`txn_count` on only 8,166/25,278 (32%) — different semantics (trade prints,
not contracts), many zeros. No independent published count exists → all
1,352 stay unresolved by nature.

## Lineage audit (T06/T12 — empirical, not name-based)

| Source | Verdict | Evidence |
|---|---|---|
| menace_full unadjusted | **chukul lineage — NOT independent** | top-10 overlaps: open 26,041/26,065, close 25,898/26,065, volume 26,030/26,065 identical to chukul_historydata |
| aabishkar2 | unusable | covers 0/10 top-10 conflict symbols (74-symbol old cohort) |
| sharehub_ltp_cache | NEPSE-history-API lineage | ltp==chukul close 25,811/26,063, volume 25,938/26,063; diffs cluster 2022/2026 (stale-LTP artifacts); no OHLC fields regardless |
| srijan group | distinct on open | agrees with chukul/menace on close 96%+ but open only ~53% — the published-open split is real |
| NepseAlpha | inaccessible | Cloudflare HTTP 403 |
| Bullhouse | unreachable | connection failure |
| ChartNepali | unverifiable | JS app; historical provenance not machine-checkable |
| NepseSage | inaccessible | Next.js HTML shell, no JSON API |
| nepseapi.com | excluded | key-gated paid API |

## Deliverable for Agent 1 (T13)

`evidence/agent6_correction_candidates_2026-12-01.csv` — **291 field-level
correction candidates** across 281 unique gap_ids:

- 172 `close` → candidate = srijan published close; supporting
  `G_SRIJAN,G_FS_CLOSE_TAPE_MAXID`; dissenting `G_CHUKUL`
- 119 `turnover` → candidate = published turnover (all published agree);
  supporting `G_FS_TURNOVER_DEDUP` + published groups

Each row carries `confidence=SECONDARY_CONSENSUS_FLOORSHEET_TAPE`,
`requires=independent_reviewer_approval_and_release_gate`,
`admitted_records=0`. Same evidentiary grade as P301's
`SECONDARY_CONSENSUS_*` dispositions — reviewer decides.

`evidence/agent6_unresolved_field_recovery_2026-12-01.csv` — all 567
field-rows with floorsheet metrics (n_contracts, volume/turnover all+lot10+
dedup, VWAPs, extreme-ID rates, odd-lot counts, dup-row counts) and per-field
verdicts. `.json` summary pins inputs, calibration, lineage audit, residual
blockers.

## Before/after unresolved coverage

| Field | Before (P307) | After (this recovery) | Residual |
|---|---:|---:|---:|
| close | 179 | **7** | 5 no-coverage + 2 third-value |
| turnover | 130 | **11** | floorsheet-thin dates |
| open | 258 | 258 | chronology/official-open blocker |
| txn_count | 1,352 | 1,352 | single-source by nature |

Field-level candidates cover 281 of 397 symbol-dates; opens remain the
hard blocker (needs verified execution chronology or official open feed).

## Tests

`test_agent6_unresolved_field_recovery.py` — 12 tests: tolerance bounds
(rounding noise accepted, ≥0.29% conflicts rejected), verdict logic on
synthetic fixtures, real-evidence pins (291 candidates = 172 close + 119
turnover; known-row AHPC 2015-04-22 close=350 triple-check).

## Hard blockers (unchanged)

- Verified execution chronology for kaggle 2015–2016 floorsheets (open).
- Official NEPSE daily summaries/opens before ~2025-12 (endpoint depth cap).
- Floorsheet coverage gaps: 2016-03-16/21 files absent; 2015-07-27 &
  2016-08-01 thin tapes for the residual turnover conflicts.
- Independent reviewer approval + release gate for all candidates.
