# Independent Review Package — Canonical Release (Agent 8 / PR #45)

For ChatGPT Work. Consolidates every pending authenticated decision,
the evidence behind it, and exact reproduction commands. Nothing in
this package is an approval; all requests are unsigned templates.
Updated 2026-12-02n for P169/P170 identity certification, Agent-1
P316/P317 quarantine resolution, Agent-7 PR #50 reconstruction
evaluation, and record-level certification.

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
- **New authenticated path (T04):** `verify_duplicate_policy()`
  requires `evidence/duplicate_admission_policy_approval.json` with
  `kind=duplicate_admission_policy`, `decision=APPROVED`,
  `request_sha256` bound to the request file bytes, non-generator
  reviewer, timezone-aware non-future `decided_at`, non-empty
  rationale. Absent/forged/stale/self-approved →
  `PENDING_AUTHENTICATED_POLICY`, `dedup_applied=false`. Adversarial
  tests: `test_duplicate_policy_fail_closed_and_bound`.

### 1d. Agent-1 P317 field-level corrections — 8,348 consensus fields

- `evidence/p317_field_correction_requests_2026-12-02.csv` (+`.json`)
  — PARTIAL_FIELD_CORRECTION semantics, never complete candles;
  restrictions: Agent-4 CA basis review, Agent-5 dedup pending,
  Agent-7 chronology (tape order never used).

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
  (`repeats_quarantine_match` from
  `admission_evidence_repeats_2026-11-29.csv`) → 189 symbols show an
  exact 95-session contiguous tail. Record-level revalidation ledger
  `evidence/june26_2026_quarantine_revalidation.csv` (633 rows:
  359 official + 274 ShareSansar) delivered to Agent-1's P317
  workflow; P317 triaged 38,205 quarantined records on 146
  verified-zero-bar sessions → 0 recoverable through existing
  evidence (`p317_quarantine_triage_summary_2026-12-02.json`).
  Note ShareSansar shares the single NEPSE-history OHLCV lineage —
  not independent corroboration.
- P315 recovery candidates: 35,527 complete-consensus + 11,911
  unresolved symbol-date pairs reconciled
  (`p315_candidate_reconciliation_v2_2026-12-02.json`), 0 canonical
  overlap. P317 reassessment
  (`p317_p315_candidate_reassessment_2026-12-02.json`): all 35,527
  overlap existing partitions; 0 genuinely new keys.
- Agent-7 reconstruction (PR #50 @ `b177fafb`): 15,424 incremental
  rows / 44 sessions evaluated
  (`t05_reconstruction_reconciliation_2026-12-02n.json`): 8,947
  overlap canonical, 6,477 new 2026 pairs — ALL
  `HOLD_UNRESOLVED_ORDER` (open/close unresolved, chronology
  UNAVAILABLE). T07 eligibility gate verdict FAIL_CLOSED
  (`t07_eligibility_gate_results.json`). **0 admitted.**
- Record-level certification
  (`canonical_record_certification_2026-12-02n.csv`, 211,311 rows):
  identity/lifecycle/session/provenance/PIT/admission all VERIFIED,
  but `ca_clearance=UNVERIFIED` and `price_basis=RAW_UNADJUSTED` on
  every record → **0 eligible**. Missing evidence is reported, not
  fabricated.
- Corporate actions / price basis: canonical rows are UNADJUSTED raw;
  scanner requires per-row CA clearance + reviewed price basis —
  currently unmet (see §4).

## 4. Scanner / consumer compatibility findings

- Agent 9 consumer (`scripts/staging_release_refresh.py`, scanner-pro
  `deploy/staging-phase1`): shared schema now documented in
  `docs/RELEASE_BUNDLE_SCHEMA.md` (schema
  `nepse-release-manifest/2`); `bundle` subcommand emits
  `payload_sha256` per-file map + `dataset_sha256` binding +
  `record_eligibility` copied from the certification ledger +
  `staging_only`/`production_activation=false` + `activation`
  block. Consumer verified fail-closed: research-only bundle →
  REJECT; synthetic admitted → DRY-RUN OK; tampered
  `dataset_sha256` → REJECT; `research_only` admission_state →
  REJECT; apply writes `.last-applied-<version>` rollback marker.
  The consumer is NOT weakened; an adapter on the Agent-9 side is
  still required before any import.
- Agent 2 runtime gate (`backend/app/scanner_eligibility.assess`):
  fed real canonical rows with no reviewed evidence → every row
  rejected. Record-level eligibility manifest:
  `evidence/scanner_record_eligibility_manifest_2026-12-02n.json` —
  211,311 records / 204 symbols, **0 eligible records, 0 eligible
  symbols, 0 warmup-sufficient at every horizon (50/150/200/252)**.
  BUY stays disabled; no evidence combination currently yields
  eligibility.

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
python3 tools/canonical_release.py --root . rehearsal
python3 -m unittest test_canonical_release   # 30 tests
```

## 6. Dependency bindings

`evidence/release_dependency_registry_2026-12-02.json` — 19 entries,
PRs #35–#52, full 40-char SHAs + artifact SHA-256. Required deps
byte-verified locally at build; delivered ≠ accepted. New this round:
PR #38 (P164 listing/ISIN review), PR #50 (Agent-7 chronology/
reconstruction), PR #51 (P169 lifecycle recovery), PR #52 (P170
identity certification); PR #42 artifact+head and PR #46 head
refreshed to latest.
