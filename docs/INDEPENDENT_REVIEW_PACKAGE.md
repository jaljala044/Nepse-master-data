# Independent Review Package — Canonical Release (Agent 8 / PR #45)

For ChatGPT Work. Consolidates every pending authenticated decision,
the evidence behind it, and exact reproduction commands. Nothing in
this package is an approval; all requests are unsigned templates.

## 1. Pending authenticated requests

### 1a. Identity lifecycle admissions — P165 (30 requests)

- Artifact: `evidence/p165_admission_requests.json` (vendored from
  PR #44 @ `3f0a0f58`, blob-identical)
- Methodology: `p165.v1`; kind `identity_lifecycle_admission_request`
- Each request binds: `request_id`, `record_key{symbol,field,security_id}`,
  `evidence_sha256`, `proposed_value`, source evidence excerpts.

### 1b. Instrument-classification admissions — P168 (118 requests)

- Artifact: `evidence/p168_admission_requests_2026-12-02.json`
  (vendored from PR #49 @ `6ea551a2`, blob-identical)
- Methodology: `p168.v1`; kind `security_identity_admission_request`
- Universe: `evidence/p168_instrument_classification_2026-12-02.json`
  — 952 symbols: 490 ordinary_equity, 124 promoter_share,
  3 preference_share, 90 debenture, 74 mutual_fund, 171 unclassified.
  Only ordinary-equity candidates may ever enter the tradable
  universe, and only via signed approval.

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

Release-gate approvals (canonical admission) follow the existing
`tools/release_gate.py` flow — unchanged, human-only.

## 3. Unresolved restrictions (cannot be signed away)

- `broker_aggregates`: producer local-only/gitignored → partition
  `unavailable`; no broker-derived signal may be produced.
- Coverage gaps: 258,973 missing security-date rows classified in
  `release_coverage_gaps_*.csv`; only ~2,942 have floorsheet trade
  evidence (true gaps). `no_transaction_evidence_unresolved` is NOT
  confirmed non-trading — needs a complete transaction tape.
- Session `2026-06-26`: verified_open (official evidence) but ALL
  candidate rows Tier-D quarantined (`repeats_quarantine_match`) →
  189 symbols show an exact 95-session contiguous tail. Recovery
  ledger: `evidence/p95_boundary_recovery_2026-12-02k.csv` for Agent 1.
- P315 recovery candidates: 35,527 complete-consensus + 11,911
  unresolved symbol-date pairs reconciled
  (`p315_candidate_reconciliation_v2_2026-12-02.json`), 0 canonical
  overlap, `admitted_records=0`.
- Corporate actions / price basis: canonical rows are UNADJUSTED raw;
  scanner requires per-row CA clearance + reviewed price basis —
  currently unmet (see §4).

## 4. Scanner / consumer compatibility findings

- Agent 9 consumer (`scripts/staging_release_refresh.py`, scanner-pro
  `deploy/staging-phase1`): expects `nepse-release-manifest/1|2`
  row-level format. Verified behavior in isolated fixtures:
  research-only bundle → REJECT (missing keys); synthetic admitted →
  DRY-RUN OK; tampered `dataset_sha256` → REJECT; `research_only`
  admission_state → REJECT; apply writes `.last-applied-<version>`
  rollback marker. Our generation bundle is intentionally NOT in that
  schema — an adapter manifest is required before any import; until
  then the consumer fails closed, which is correct.
- Agent 2 runtime gate (`backend/app/scanner_eligibility.assess`):
  fed real canonical rows with no reviewed evidence → every row
  rejected (`security_identity_unverified`, `session_unverified`,
  `source_provenance_unverified`, `price_basis_unverified`,
  `corporate_action_clearance_unverified`, `availability_unverified`).
  Result: the release cannot produce scanner recommendations until
  per-row evidence review exists — no BUY signal path is open.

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
python3 -m unittest test_canonical_release   # 29 tests
```

## 6. Dependency bindings

`evidence/release_dependency_registry_2026-12-02.json` — 15 entries,
PRs #35–#49 + scanner contract, full 40-char SHAs + artifact SHA-256.
Required deps byte-verified locally at build; delivered ≠ accepted.
