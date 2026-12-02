# Agent 10 — acceptance package (N01–N10)

Branch: `agent10/anomaly-session-filter-acceptance`
Baseline: `3581034ce6d4497ba99a6b1d79b3510cb49904e1`
Scope decision applied: project window is **2015-01-01 onward**; pre-2015
rows preserved as reference, excluded from production window.
All artifacts research-only; `admitted_records=0`.

## N01–N10 resolution matrix

| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| N01 | 2015-onward scope separation; pre-2015 preserved separately | SYNTHETIC_TEST_PASS | `test_agent10_session_filter_acceptance.py` case B; `agent10_ahpc_2015scope_dispositions_2026-12-02.json` |
| N02 | 168 AHPC residual reassessment (pre-2015 vs in-scope vs calendar states) | INTEGRATION_PASS | `evidence/ahpc_168_residual_disposition_2026-12-02.json`: 168 pre-2015 VERIFIED_OPEN reference; 7 in-scope 2015+ VERIFIED_OPEN already ShareHub-supported repair candidates |
| N03 | Fresh shadow comparison of `--require-open-session` vs authoritative calendar | INTEGRATION_PASS | `evidence_nsfilter/` generation; `agent10_downstream_execution_2026-12-02.json#candidate_feed_comparison` |
| N04 | Per-record dispositions for all removed observations; reconcile 78,923 Tier D / 897 Tier C | INTEGRATION_PASS | `evidence/nsfilter_per_record_dispositions_2026-12-02.json` (55,728 HOLD_UNVERIFIED_DATE, 24,092 QUARANTINE_NONTRADING); `nsfilter_tier_set_equality_verification_2026-12-02.json` |
| N05 | Mandatory cases A–E | SYNTHETIC_TEST_PASS | `test_agent10_session_filter_acceptance.py` — 8/8 PASS (incl. identical-count/different-price detection) |
| N06 | Reassess 232 revalidation items + 11 official-confirmed HLC + 17 ShareHub H/L + extra H/L + 13 CHL + SYPNL + conflicts/anomalies, deduplicated | INTEGRATION_PASS | `tools/agent10_correction_ledger.py` → `evidence/agent10_correction_request_ledger_2026-12-02.csv` (1,489 deduplicated requests) |
| N07 | Correction ledger fields complete (15 required fields + population/sources) | SYNTHETIC_TEST_PASS | ledger CSV columns; geometry/calendar/approval gates in `tools/agent10_downstream_consumer.py` |
| N08 | Invalid-geometry vs verified-replacement distinction; price basis; source bytes; independence rules | INTEGRATION_PASS | confidence tiers LOW_SAME_LINEAGE…HIGH_OFFICIAL_PRIMARY; Zeuton=lineage; ATO=hypothesis; chukul timestamp-order not used for chronology |
| N09 | No correction applied without authenticated approval; single shared SYPNL request | INTEGRATION_PASS | all 1,489 `PROPOSED_REPAIR_PENDING_RELEASE_GATE`; consumer gate result `REJECTED_NO_APPROVAL` |
| N10 | Acceptance package + reproducible tests + merge-readiness | READY_FOR_INDEPENDENT_REVIEW | this document; `python3 -m unittest discover` = 174 tests OK |

## Corrected 2015-onward scope ledger

- Canonical candidates reviewed: 526,348; in-scope (≥2015-01-01) subset per
  `release_gate_scope_10y_2026-11-29.json` semantics, now keyed to 2015
  boundary: pre-2015 rows remain tiered evidence, excluded from production
  window.
- Session-filtered generation removes exactly 79,820 candidate keys
  (79,430 ShareSansar + 390 chukul phantom/non-session), 0 added keys,
  0 value diffs on 366,828 shared keys (exact OHLCV comparison).
- Tier A/B record sets and values verified identical between canonical and
  filtered generations (`nsfilter_tier_set_equality_verification`).

## Deduplicated anomaly inventory (correction-request ledger)

1,489 unique (symbol,date,field) requests:

| Population | Requests | Confidence ceiling |
|---|---|---|
| open_field_repair_archive (ATO, official-confirmed) | 571 | HIGH_OFFICIAL_PRIMARY |
| fail72_verified_fields | 350 | VERIFIED_FIELD_LEVEL |
| ato_repair_candidates_chukul (same-lineage) | 518 | LOW_SAME_LINEAGE |
| revalidated221_sharehub (H/L geometry) | 35 | MEDIUM_SINGLE_INDEPENDENT |
| ledger_anomaly_repair | 14 | MEDIUM_FLOORSHEET_PROXY |
| sypnl_close_suspect (shared w/ Agent 1) | 1 | HIGH_TWO_SOURCE_AGREE |

Exclusions emitting zero requests: 2,386 genuine-conflict + 3,125
genuine-anomaly keys (in-window adjudications sided with archive;
floorsheet rows are proxy artifacts, not verified replacements);
168 AHPC pre-2015 residuals (out of scope, preserved).

## Downstream execution results (`agent10_downstream_execution_2026-12-02.json`)

- Feed comparison (evidence feeds): sessions/lifecycle/exceptions/repeats —
  0 removed, 0 added, 0 value diffs (exact-row Counter match).
- Candidate feeds: sharesansar −79,430, chukul −390, exception_ledger 0;
  `nepse_official` = NSFILTER_GENERATION_MISSING (filtered generation
  predates that source; fresh regeneration requires `data/` staging not
  present in this worktree → PARTIAL, tracked).
- Correction consumption: 1,489 staged pending approval; promotion
  REJECTED_NO_APPROVAL (no `release_gate_approval.json`).
- Agent 8 consumer precondition: FAIL_CLOSED_NO_APPROVAL —
  `canonical_release.verify_admission_chain` requires approval↔admission
  SHA binding; absent approval ⇒ zero admitted.

## Latest dependency SHAs

- master-data baseline: `3581034ce6d4497ba99a6b1d79b3510cb49904e1`
- scanner PR #469 head: `e86b94de` (base main, mergeable=True, ~1,281 files)
- scanner PR #476 head: `7853fb99` (base main, mergeable=True, 24 files)
- scanner PR #549 head: `9885fcdd` (Agent 11 adversarial QA, open)
- scanner PR #554 head: `51383df4` (CW-B13–B20, CI green)
- master-data PR #45 (Agent 8 canonical-release): `3167343c` open
- master-data PR #55 (Agent 1): `40397bd6`; #48 (Agent 4): `bc5220c4`;
  #54 (Agent 6): `ccfb60cd`; #50: `761c0469`

## Merge-readiness — scanner PRs #469 / #476

- File-level overlap between #469 (~1,281 files) and #476 (24 files):
  **zero shared paths** — no textual conflict expected; both report
  `mergeable: true`.
- #476 is research-only (`admitted_records=0` semantics, review boundary
  modules); #469 is the upstream lifecycle/calendar evidence baseline that
  master-data pins (`pr469_baseline_manifest.json` @ `855013e7`; PR head has
  since advanced to `e86b94de` — **dependency drift: master-data pin is 2+
  commits behind PR head**; re-pin required before merge).
- #469 includes the daily-capture workflow; `schedule:` triggers only on
  default branch — workflow is inert until merge to `main`.
- Neither PR merged automatically; both require human review.
- Obsolete-classification check: master-data correction PRs #30/#32/#33/#36/
  #37/#39/#40 supersede earlier adjudication artifacts — Agent 10 ledger
  consumes only the latest verified populations; no obsolete classes
  integrated.

## Reproduce

```bash
cd <repo root>
python3 -m unittest discover            # 174 tests, ~55s
python3 test_agent10_session_filter_acceptance.py   # 8 acceptance cases
python3 tools/agent10_correction_ledger.py          # rebuild ledger
python3 tools/agent10_downstream_consumer.py        # gates + comparisons
python3 tools/release_gate.py request --root . --stamp 2026-11-29 \
  --tiers evidence/exception_admission_tiers_2026-11-29.json
```

## Remaining external blockers

1. `release_gate_approval.json` signature — unlocks 213,051 Tier A +
   35,400 Tier B and all 1,489 staged correction requests.
2. Fresh `--require-open-session` regeneration including `nepse_official`
   candidates — needs `data/` staging (~6 GB) outside this worktree.
3. Primary NEPSE debut/relisting notices for unverified equities.
4. Official OHLC backfill beyond ~12-month endpoint cap.
5. Human merge decisions on PRs #469, #476, #549, #554 and master-data
   PRs #45/#48/#50/#54/#55.
