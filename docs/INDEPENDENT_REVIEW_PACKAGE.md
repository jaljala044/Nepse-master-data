# Independent Review Package — Canonical Release (Agent 8 / PR #45)

For ChatGPT Work. Consolidates every pending authenticated decision,
the evidence behind it, and exact reproduction commands. Nothing in
this package is an approval; all requests are unsigned templates.
Updated 2026-12-02o: Agent-1 P318 June-26 adjudication + quarantine
root-cause, Agent-4 PR #48 CA/price-basis engine, Agent-3 P171
identity integration, Agent-7 PR #50 new head, cryptographic
duplicate-policy verification (A32), hardened record certification
(A33–A36), generation-bound readiness states (A37–A38), and the
consolidated review queue `evidence/release_review_queue_2026-12-02o.json`.

## 1. Pending authenticated requests

### 1a. Identity lifecycle admissions — P165 (30 requests)

- Artifact: `evidence/p165_admission_requests.json` (vendored from
  PR #44 @ `3f0a0f58`, blob-identical)
- Methodology: `p165.v1`; kind `identity_lifecycle_admission_request`

### 1b. Instrument-classification admissions — P169 (118 requests)

- Artifact: `evidence/p169_admission_requests_v2_2026-12-02.json`
  (vendored from PR #51 @ `5dd83d47`; supersedes the P168 request
  contract — same 118 `request_id`s re-issued under `p169.v1` with
  `evidence_sha256` bindings; evaluated once, never double-counted)
- Kind `security_identity_admission_request`; all 148 requests
  (30 P165 + 118 P169) flow through the same P154-HMAC/P156-keyring
  verifier and currently report `BLOCKED_APPROVAL`.
- Classification universe (latest, P170 @ PR #52 `ca3ea601`):
  `evidence/p170_instrument_classification_2026-12-02.json` —
  490 ordinary_equity, 290 promoter_share, 90 debenture,
  74 mutual_fund, 8 preference_share, **0 unclassified**
  (P170 resolved the 25 P169-unclassified via authoritative
  NEPSE securityName evidence). P169/P168 artifacts retained as
  superseded provenance. Only ordinary-equity candidates may ever
  enter the tradable universe, and only via signed approval.

### 1c. Duplicate-resolution policy — 37,699 identical groups

- Verification: `evidence/duplicate_membership_verification_2026-12-02k.json`
  — every group re-counted against source candidates: all size-2,
  0 mismatches, 0 conflicting values.
- Member ledger (all source refs preserved):
  `releases/generations/<gen>/held/duplicate_groups.csv`
- Request template: `evidence/duplicate_resolution_policy_request_2026-12-02k.json`
  — proposes count-once + minimal-provenance citation under the audit
  order; alternatives documented (multi-source attestation,
  lineage-aware counting since OHLCV archives share one NEPSE-history
  lineage).
- **Authenticated path (T01/A32):** `verify_duplicate_policy()` now
  requires a P154-HMAC attested envelope
  (`attestation_version=p166.v1`) signed by an authorized
  `NEPSE_OPERATOR_KEYRING` key. The signed payload must bind the
  exact request-file SHA-256, an approved `policy_id` (allowlist of
  3), `decision=APPROVED`, non-generator reviewer, timezone-aware
  non-future `decided_at`, optional `expires_at` (expired → reject),
  and non-empty rationale. Revocations via
  `evidence/duplicate_policy_revocations.json`. Forged reviewers,
  unsigned approvals, unknown policies, altered requests, bad
  signatures and expired approvals all fail closed →
  `PENDING_AUTHENTICATED_POLICY`, `dedup_applied=false`. Adversarial
  coverage: `test_duplicate_policy_fail_closed_and_bound` (15 cases).

### 1d. Agent-1 P317/P318 corrections & quarantine decisions

- P317 field corrections: 8,348 requests
  (`p317_field_correction_requests_2026-12-02.csv`) → P318
  certification: **207 certified** (128 RECORD_LEVEL_P316 +
  79 FIELD_LEVEL_P315), **8,141 rejected CA_BASIS_UNRESOLVED**
  (`p318_field_certification_2026-12-02.json`). Semantics:
  PARTIAL_FIELD_CORRECTION only — never complete candles.
- P318 June-26 adjudication (`p318_june26_decisions_2026-12-02.json`):
  359 official observations evaluated → **267 ADMISSION_CANDIDATE**
  (tape confirms published), **18 CORRECTION_CANDIDATE** (tape
  refutes), **74 HOLD** (partial HL/V match). Root cause confirmed:
  upstream `repeated_adjacent_ohlcv_candidates` rule; tape
  adjudication now distinguishes genuine repeats (18,849) from stale
  vendor carry (5,853), identity/lifecycle blocks (13,428) and
  invalid evidence (75) across 38,205 quarantined records.
  Record-level detail artifact `p318_june26_record_decisions_*.json`
  is referenced but NOT committed to PR #46 — flagged
  AWAITING_DETAIL_ARTIFACT in the review queue.
- w200 absent pairs probe (`p318_w200_targeted_probe_2026-12-02.json`):
  411 pairs → 312 NO_TRADES_IN_TAPE (consistent non-trading, needs
  confirmation before gap closure), 99 NO_TAPE_FILE (still no
  evidence).
- SYP decision: PROPOSE_CLOSE_1385 (hold P315 1383).
- Agent-4 price-basis decisions on 291 disputed candidates
  (`p_agent4_price_basis_decisions_2026-12-02.json/.csv`):
  69 PRICE_BASIS_CONSISTENT_RAW, 222 consistent-raw with
  CA_FY_WINDOW overlap (ex-date unverified); residual holds belong
  to Agent-5 dedup / Agent-7 chronology.
- Agent-3 P171 (`p171_*`): row-level scan of 577k reconstructed rows
  → 0 eligibility_verified; unresolved register 42 genuinely
  unknown + 2 malformed + 21 predecessor (Agent-4 dependency);
  G5 reassessment: 153,611 rows now identity-resolved, 26,455 still
  uncovered; consumer tests all PASS; frozen review manifest pins
  our engine.

## 2. Human signing procedure (no signatures generated here)

Identity approvals use the P154 HMAC scheme via Agent 3's P166
verifier (`tools/p166_admission_integration.py`):

1. Run `python3 tools/p166_admission_integration.py approvals`
   (or the engine's `verify_identity_approvals`) to enumerate
   requests and emit per-request approval templates
   (`PENDING_REVIEW`, empty signature — never verifiable).
2. Human reviewer fills the payload: `decision=APPROVED`,
   `reviewer` (must not be a generator identity), `decided_at`
   (timezone-aware, not future), `rationale`, plus binding fields
   (`request_sha256`, `record_key`, `proposed_value_sha256`,
   `original_value_sha256`, `methodology_version`, `effective_dates`,
   `restrictions`, `source_hashes`).
3. Sign `payload` with `p154_capture_attestation.sign(payload, key)`
   using an operator keyring key (`key_id` = `k_<sha256[:16]>`).
4. Write envelope `{"kind":"identity_record_approval",
   "attestation":{"attestation_version":"p166.v1",
   "signer_key_id":...,"payload":...,"signature":...}}` to
   `evidence/identity_record_approvals/<request_id>.json`.
5. Export keyring OUTSIDE the repo (`NEPSE_OPERATOR_KEYRING=/path`);
   the P156 loader refuses in-repo keyrings.
6. Re-run verification — only then can `identity_admission.state`
   become APPROVED. Revocations:
   `evidence/identity_approval_revocations.json`.

The duplicate policy (§1c) uses the same trust model: a human-written
`duplicate_admission_policy_approval.json` bound by SHA-256 to the
request file — the artifact IS the authenticated act.

Release-gate approvals (canonical admission) follow the existing
`tools/release_gate.py` flow — unchanged, human-only.

## 3. Unresolved restrictions (cannot be signed away)

- `broker_aggregates`: producer local-only/gitignored → partition
  `unavailable`; no broker-derived signal may be produced.
- Coverage gaps: 258,973 missing security-date rows classified in
  `release_coverage_gaps_*.csv`; Agent-1 P317 reconciled the ledger
  (`p317_agent8_gap_reconciliation_2026-12-02.json`): 7,058
  no-evidence pairs total, only 411 within the w200 window.
  `no_transaction_evidence_unresolved` is NOT confirmed non-trading.
- Session `2026-06-26`: verified_open (official evidence, 359
  securities) but ALL candidate rows Tier-D quarantined
  (`repeats_quarantine_match`) → 189 symbols show an exact 95-session
  contiguous tail. **P318 adjudication complete** (see §1d): tape
  confirms 267 published bars → ADMISSION_CANDIDATE pending release
  gate; 18 corrections; 74 holds. Record-level revalidation ledger
  `evidence/june26_2026_quarantine_revalidation.csv` (633 rows)
  remains the input-side handoff. P317 triaged 38,205 quarantined
  records → root causes now itemized (18,849 genuine repeat
  observations, 5,853 stale vendor carry, 13,428 identity/
  lifecycle, 75 invalid). ShareSansar shares the single
  NEPSE-history OHLCV lineage — not independent corroboration.
- P315 recovery candidates: 35,527 complete-consensus + 11,911
  unresolved symbol-date pairs reconciled
  (`p315_candidate_reconciliation_v2_2026-12-02.json`), 0 canonical
  overlap. P317 reassessment
  (`p317_p315_candidate_reassessment_2026-12-02.json`): all 35,527
  overlap existing partitions; 0 genuinely new keys.
- Agent-7 reconstruction (PR #50, head `d2536fd7`): 15,424
  incremental rows / 44 sessions evaluated
  (`t05_reconstruction_reconciliation_2026-12-02n.json`): 8,947
  overlap canonical, 6,477 new 2026 pairs — ALL
  `HOLD_UNRESOLVED_ORDER`. New head adds full eligibility gates,
  calendar to 2026-11-27, timestamp-verified intraday (168 dates,
  gzipped — not vendored); `t05_bad_records` ledger: 9
  zero-price/empty contracts excluded, not fabricated.
- Record-level certification
  (`canonical_record_certification_2026-12-02o.csv`, 211,311 rows,
  hardened A33–A36): identity/lifecycle/session verified;
  `source_provenance` now requires exact OHLCV binding to the
  selected candidate observation; `admission_authority` verified
  via membership in the approval-bound approved key set;
  `point_in_time` requires `available_at` on/before the trade date
  (acquisition/verification time never substituted) → effectively
  UNVERIFIED for this research snapshot; `raw_price_eligible` =
  VERIFIED (valid raw observations) while `adjusted_series_eligible`
  = UNVERIFIED pending Agent-4's CA adjustment engine (PR #48
  delivered: consolidated CA events + 291 price-basis decisions);
  `ca_clearance` UNVERIFIED. **0 fully eligible.**
- Readiness is now reported as separate states (A38) in every
  acceptance report: BUILD_PASS / INTEGRITY_PASS /
  DATA_CERTIFICATION_PASS / SCANNER_READY / BACKTEST_READY /
  PRODUCTION_READY — overall `BLOCKED_PENDING_DEPENDENCIES` while
  critical gates remain blocked.
- Corporate actions / price basis: canonical rows are UNADJUSTED raw;
  scanner requires per-row CA clearance + reviewed price basis —
  currently unmet (see §4).

## 4. Scanner / consumer compatibility findings

- **Agent 9 — executed real integration (2026-12-02o):**
  `evidence/agent9_manifest_v2_integration_2026-12-02o.json`.
  Actual `staging_release_refresh.py` consumer run against the real
  `rel-2026-12-02n` bundle (`nepse-release-manifest/2`):
  **DRY-RUN OK** — 21 files hash-verified, 338,493 rows,
  `blocked_datasets=[broker_aggregates]`, `admitted=0`. Six
  rejection paths verified: self_activation ALLOWED, gate not
  required, admitted_records without gate evidence, forbidden
  ADMITTED dataset state, missing dataset_sha256, bad bundle_id —
  all REJECT rc=2. Consumer unchanged.
- **Agent 2 — executed real integration (2026-12-02o):**
  `evidence/agent2_scanner_eligibility_integration_2026-12-02o.json`.
  Real `scanner_eligibility.assess` on canonical rows → rejected.
  Labelled fixtures: fully-evidenced synthetic row ACCEPTED
  (supported path proven); 6 unsupported combinations (missing CA
  clearance, unverified price basis, future availability, value
  mismatch, non-equity, unapproved source) all REJECTED.
- Record-level eligibility manifest:
  `evidence/scanner_record_eligibility_manifest_2026-12-02n.json` —
  211,311 records / 204 symbols, **0 eligible records, 0 eligible
  symbols, 0 warmup-sufficient at every horizon (50/150/200/252)**.
  BUY stays disabled.
- **Agent 3 backtesting coordination:** PIT gate tools
  (`tools/p278_pit_gate.py`, `p297_pit_gate_v2.py`) exist for when
  point-in-time evidence lands; current certification reports
  `point_in_time=UNVERIFIED` for historical decisions →
  `BACKTEST_READY=BLOCKED` in every acceptance report.
- Bundle schema reference: `docs/RELEASE_BUNDLE_SCHEMA.md`
  (`nepse-release-manifest/2`). The consumer is NOT weakened; no
  adapter weakening was needed — the v2 fields are consumed
  natively.

## 5. Reproduction commands

```bash
# rebuild candidate deterministically
python3 tools/canonical_release.py --root . build \
  --admission evidence/release_admission_2026-11-29.json \
  --stamp <new-stamp> --out releases
python3 tools/canonical_release.py --root . verify releases/generations/<gen>
python3 tools/canonical_release.py --root . contract releases/generations/<gen>
python3 tools/canonical_release.py --root . acceptance releases/generations/<gen> --stamp <s>
python3 tools/canonical_release.py --root . gaps releases/generations/<gen> --stamp <s>
python3 tools/canonical_release.py --root . decision releases/generations/<gen> --stamp <s>
python3 tools/canonical_release.py --root . bundle releases/generations/<gen> --stamp <s>
python3 tools/canonical_release.py --root . certify releases/generations/<gen> --stamp <s>
python3 tools/canonical_release.py --root . rehearsal
python3 -m unittest test_canonical_release   # 30 tests
```

Consolidated human review queue (deduplicated, per-record decisions):
`evidence/release_review_queue_2026-12-02o.json` — 148 identity
requests + 1 duplicate-policy request + June-26 session decisions +
411 w200 pairs + 8,348 field corrections + 291 disputed candidates,
each with evidence hashes and APPROVE/REJECT/DEFER options.

## 6. Dependency bindings

`evidence/release_dependency_registry_2026-12-02.json` — 20 entries,
PRs #35–#53, full 40-char SHAs + artifact SHA-256. Required deps
byte-verified locally at build; delivered ≠ accepted. Latest:
PR #46 → `673045ad` (P318 June-26 adjudication), PR #48 →
`bb9b97c9` (CA acquisition + price-basis engine), PR #50 →
`d2536fd7` (full gates + intraday), PR #53 `140eea51` (P171 identity
integration) added; PR #42 artifact+head refreshed earlier.
