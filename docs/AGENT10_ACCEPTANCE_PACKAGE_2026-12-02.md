# Agent 10 — acceptance package (N01–N26, round 3 final)

## Round 3 addendum

Branch head: `2dc8bd34` (+ docs commit). Base merged through
`04bed771` — the base now carries `release_admission_2026-11-29.json`
(213,051 keys) + plaintext `release_gate_approval.json`.

### TASK 01 — hosted CI repair

`test_no_admission` rewritten (not deleted): asserts correction requests
never carry admitted status and that the plaintext approval has no
`attestation` block. Local suite: **600/600 PASS**. Hosted CI verified
on exact head (see PR #56 checks).

### Approval-state matrix (Agent 8 v3 verifier @ `298479f1`)

`tools/agent10_gate_approval_matrix.py` →
`evidence/agent10_gate_approval_matrix_2026-12-02.json`. Executed the
actual `verify_release_gate_approval` + `verify_admission_chain`:

| Case | Gate verifier | Legacy chain |
|---|---|---|
| approval absent | REJECT `gate_approval_absent` | unreadable |
| PENDING template | REJECT `attestation_version_unsupported` | `decision_not_approved` |
| plaintext APPROVED | REJECT `attestation_version_unsupported` | admits 0 (empty keys) |
| forged signature | REJECT `invalid_signature` | — |
| revoked | REJECT `approval_revoked` | — |
| expired | REJECT `approval_expired` | — |
| valid synthetic HMAC | **AUTHENTICATED** | clean, 0 keys |
| **real repo state** | **REJECT `attestation_version_unsupported`** | **admits 213,051** |

Key finding (N24/N25): hash agreement is NOT cryptographic
authentication — the base-branch approval passes the legacy
sha-binding chain but fails the v3 attestation verifier (no p166.v1
payload, no operator keyring). No production admission is claimed by
this work.

### TASK 02 — evidence authentication (N20–N23, N26)

Ledger v3 (`tools/agent10_ledger_v3_enrich.py`): originals rebound to
RAW artifacts — exception-ledger CSV, sharesansar/chukul staging JSON
(provenance SHA-256 verified byte-for-byte), official response bodies
in scanner raw archive. `original_source_kind`: 1,488 RAW_ARTIFACT /
1 unresolved. `replacement_verified`: **1,489/1,489 VERIFIED_BYTES**.
Decimal equivalence; 0 raw-vs-recorded value mismatches. REVIEW_READY
recomputed = 1,418 (identical membership to v2, now raw-bound).

Consumer v3 (`tools/agent10_downstream_consumer_v3.py`): per-
(original-source × replacement-lineage) candle reconstruction —
proposed fields never mixed across sources. Dispositions: **1,397
staged / 21 invalid-geometry / 65 incomplete / 6 pre-2015**.

### TASK 03 — residual dispositions

`docs/AGENT10_ROUND3_DISPOSITIONS_2026-12-02.md`: 66 missing
original_value = 60 turnover + 6 volume absent from the exception
ledger schema (permanent restriction); 65 vs 66 delta = SKBBL
2014-09-18 turnover (pre-2015 → REFERENCE_ONLY). 21 geometry rejects
preserved individually.

### TASK 04 — official-inclusive session-filter regeneration

`evidence_nsfilter2/` (199 MB, committed): `build_security_master.py
--require-open-session --include-chukul` + official candidates
session-filtered (0 drops — exchange publishes trading days only).
429,457 candidates; drops 79,430 SS + 390 chukul = 79,820; **0 added,
0 value diffs** on all shared keys; evidence feeds byte-identical;
official feed sha identical to canonical. Comparison artifact:
`evidence/agent10_nsfilter2_regeneration_2026-12-02.json`.

### N19–N26 matrix

| ID | Status |
|----|--------|
| N19 | CI failure root-caused (base gained approval artifacts) → INTEGRATION_PASS |
| N20 | Raw-vs-derived distinction + re-extraction → INTEGRATION_PASS |
| N21 | Decimal equivalence + per-lineage candles → SYNTHETIC_TEST_PASS |
| N22 | Hash verification against bytes → INTEGRATION_PASS (1,489/1,489) |
| N23 | Conflicts preserved individually → INTEGRATION_PASS |
| N24 | Actual signed-verifier execution → INTEGRATION_PASS (matrix above) |
| N25 | No admission without authenticated approval → INTEGRATION_PASS |
| N26 | REVIEW_READY recomputed honestly → INTEGRATION_PASS (1,418) |

---

# Agent 10 — acceptance package (N01–N18, round 2)

## Round 2 addendum (correction-evidence completion)

Branch: `agent10/anomaly-session-filter-acceptance` — commits through
`ac2167bd` + this round. Baseline PR #56.

### TASK 01 — correction-evidence completion

Ledger rebuilt as **v2** (`tools/agent10_correction_ledger_v2.py` →
`evidence/agent10_correction_request_ledger_v2_2026-12-02.csv`):

- 1,592 raw source proposals → **1,489 ledger requests** (numeric-aware
  dedupe; the 59 apparent conflicts in the string-naive pass were
  float-format artifacts `338` vs `338.0` — **0 genuine conflicts**).
- Missing-evidence recovery from authorized archives:
  - `security_id`: **0 missing** (recovered from candidate feeds)
  - `original_source_hash`: **0 missing** (feed artifact SHA-256 +
    provenance row refs)
  - `replacement_source_hash`: **0 missing** — resolved against copied
    source bytes: `evidence/sharehub_price_history/` (6 files),
    `evidence/merolagani_unadjusted/` (12), `evidence/official_daily_
    security_prices/` (5 response bodies), `data/staging/chukul_
    historydata/`, `data/staging/kaggle_floorsheet/`
  - `original_value`: 66 still missing — 59 `turnover` + 6 `volume`
    fields whose original bytes exist in no authorized archive →
    honestly classified INCOMPLETE, not fabricated.
- Completeness: **1,418 REVIEW_READY / 65 INCOMPLETE_EVIDENCE /
  6 REFERENCE_ONLY_PRE2015** (was 1,488 missing security IDs etc. in v1).

### TASK 02 — N11–N17 mandatory cases (consumer v2)

`tools/agent10_downstream_consumer_v2.py` + `test_agent10_correction_gates.py`
(13 tests, all pass). Real-ledger dispositions on 1,489 requests:

| Disposition | Count |
|---|---|
| STAGED_PENDING_APPROVAL | 1,401 |
| REJECT_INVALID_GEOMETRY | 17 |
| INCOMPLETE_EVIDENCE | 65 |
| REFERENCE_ONLY (pre-2015) | 6 |

Cases verified: A/F conflict quarantine · B no confidence upgrade ·
C unverified-session HOLD · D complete-candle geometry (original candle
overlaid with proposals; high<low or high<close rejected) · E
NaN/Inf/nonpositive rejection · G missing source bytes/value →
incomplete · H pre-2015 reference-only.

### TASK 03 — N18 actual canonical consumer execution

`evidence/agent10_canonical_consumer_execution_2026-12-02.json`:

- Ran Agent 8's actual `canonical_release.py` (from
  `origin/agent8/canonical-release`): `rehearsal` and `build` both
  **fail closed** — `admission_kind_mismatch` + approval unreadable.
- Cryptographic binding verified, not existence-checked: forged
  approval (`request_sha256` mismatch) → `approval_request_mismatch`;
  correctly-bound synthetic pair in `/tmp/fake-root` → chain verifies
  and `admitted_keys` derives 37,699 Tier-A keys from hash-bound
  assignment artifacts (synthetic scratch only, zero repo writes).
- **Dependency drift resolved by content**: PR #469 pin `855013e7` is an
  ancestor of head `e86b94de`; **0 admission_evidence files changed** —
  feeds byte-identical, pin remains content-valid. Head adds only
  calendar-review docs + `session_calendar_evidence.py`. Approval
  artifacts on head are a PENDING template (`approved:false`) and an
  unmatched PENDING_VALIDATION submission — **no valid authorization
  exists upstream either**.
- PR #476: 24 files, zero overlap with #469, research-only.

### N11–N18 matrix

| ID | Requirement | Status |
|----|-------------|--------|
| N11 | Reassess all 1,489 requests; recover missing security IDs/hashes/values | INTEGRATION_PASS — v2 ledger, 0 missing IDs/hashes |
| N12 | Review-ready vs incomplete separation | INTEGRATION_PASS — 1,418 / 65 / 6 |
| N13 | Cases A–H mandatory behaviors | SYNTHETIC_TEST_PASS — 13/13 tests |
| N14 | Recompute counts, preserve conflicts | INTEGRATION_PASS — 1,489 recomputed from 1,592 proposals |
| N15 | Actual canonical admission + correction consumers | INTEGRATION_PASS — real canonical_release.py executed; forged/bound approval tests |
| N16 | Record-specific rejection (incomplete/forged/conflicts) | INTEGRATION_PASS — approval_request_mismatch + per-request dispositions |
| N17 | Zero admissions without valid authorization | INTEGRATION_PASS — admitted_records=0 everywhere |
| N18 | Dependency drift via content comparison; no auto-merge | INTEGRATION_PASS — 0 feed files changed pin→head; neither PR merged |

---

# Agent 10 — acceptance package (N01–N10, round 1)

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
