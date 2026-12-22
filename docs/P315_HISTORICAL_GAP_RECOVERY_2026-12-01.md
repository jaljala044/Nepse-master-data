# P315 — Historical OHLCV Gap Recovery Candidates, 2017+ (issue #28 follow-on)

Generated: 2026-12-01 · Branch: `agent1/historical-ohlcv-acquisition-2017-onward` · Scope: 2017-01-01 → latest completed session (2026-06-26 per P157 register)

`admitted_records=0` · `production_activation=false` · Review-only candidates: index `evidence/p315_recovery_candidates_2026-12-01.json` + per-year shards `p315_recovery_candidates_YYYY_2026-12-01.json` (`p315_historical_recovery_v1`, `p150.approval.v1`).

## T01 — Actual missing records

P157 coverage register: **153 sessions 2017+ with zero verified bars** (of 159 total; 6 pre-2017 out of scope). All are `VERIFIED_OPEN`/`VERIFIED_EXCEPTIONAL_OPEN` — genuine trading sessions, not calendar artifacts. Concentration: 2024 (56), 2025 (61), 2026 (28), 2018 (5), 2020 (2), 2021 (1). Symbol-level evaluation: **47,438 symbol-date pairs** (srijan universe, the only source covering all 153 sessions).

## T02–T07 — Acquisition findings

| Source | Result |
|---|---|
| NEPSE official today-price | **BLOCKED — no historical depth.** Endpoint serves "today" snapshots; pinned captures cover 2025-11-27→2026-11-27 daily increments only. Cannot query arbitrary past sessions. No auth bypass attempted. |
| ShareSansar | Staged `sharesansar_ohlcv_2015_2026` covers 145/153 sessions — Tier-D lineage, corroboration only, never votes. |
| ShareHub | `sharehub_ltp_cache` monthly JSONs cover all gap-date months — same NEPSE-history lineage as chukul/zeuton (documented), non-independent. |
| Chukul | Covers 147/153 sessions. Missing: 2018-11-06/11/12/13, 2018-12-05, 2021-03-07 — all VERIFIED_OPEN with floorsheet recon; chukul simply lacks bars (upstream gap, not phantom dates). |
| srijan/zeuton/ibliss/ten_year | **One lineage** (documented P312): srijan covers 153/153, zeuton 153, ten_year 153, ibliss partial. |
| Floorsheet recon (P213) | Covers 152/153 (only 2018-11-11 absent) — independent transaction-tape lineage; votes H/L/V/T only. |

**New downloads: 0 bytes.** Every missing session is already present in staged sources — acquisition gap is an *admission* gap, not a *collection* gap. No duplicate downloads performed (T05).

## T09 — Source independence

Three independent lineages voted: `G_SRIJAN` (srijan+zeuton+ibliss+ten_year[srijan]), `G_CHUKUL` (chukul+ten_year[chukul_*]), `G_FS` (floorsheet recon). SharesSansar/ShareHub/menace = same upstream NEPSE-history lineage or Tier-D — corroboration only. Intra-group disagreement → group abstains (no last-row-wins).

## T10/T13 — Validation + candidates

Per-field consensus (exact Decimal, ≥2 independent groups): **259,286 CANDIDATE_CONSENSUS field values**, 25,342 UNRESOLVED_SINGLE_SOURCE. Record candidates require full O/H/L/C/V consensus + candle geometry + identity + session gates:

- **35,527 RECOVERY_CANDIDATE** full-candle records
- **11,911 UNRESOLVED** pairs (mostly open/close single-source on the 6 chukul-missing dates + chukul/srijan disagreements — concentrated 2024–2026)

Each candidate carries per-field `supporting_groups` + `dissenting` values, security_id, validation verdicts; full per-artifact `provenance` (source|artifact per group) is in the staging artifact `data/staging/p315_recovery_candidates_full_2026-12-01.json` (not committed — oversized). **805 source artifacts SHA-256 hashed** in `p315_source_hash_manifest_2026-12-01.csv`.

## T14 — Coverage report (`p315_acquisition_report_2026-12-01.json`)

- Missing sessions before: 153 · Symbol-date pairs evaluated: 47,438
- Downloaded records: 0 (all staged) · Newly recovered candidates: 35,527
- Invalid/quarantined: 0 fabricated — unresolved stay unresolved
- Remaining gaps: 11,911 pairs + all fields pending independent review
- Bytes downloaded: 0 · Source hashes: 805 artifacts

## T15 — Delivery

`tools/p315_historical_gap_recovery.py`, `test_p315_historical_gap_recovery.py` (10 tests), this doc, 6 evidence artifacts. Candidates require independent review + release gate — no self-approval, no merge, no admission.
