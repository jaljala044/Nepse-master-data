# Final Acceptance Package — Agent 8 / PR #45

Consolidated package for ChatGPT Work covering audit findings
A32–A76, the authenticated-release hardening rounds, human-review
workflow, latest producer integrations, and real consumer acceptance.
Branch `agent8/admission-readiness` (PR #62, baseline
`298479f1`); exact head SHA is reported in the delivery message.

## 1. Audit finding resolution map

| Finding | Resolution | Evidence |
|---|---|---|
| A32 duplicate-policy auth | P154-HMAC `p166.v1` envelope, P156 external keyring, policy_id allowlist, expiry + revocation | `verify_duplicate_policy()`; 15-case adversarial test |
| A33 historical PIT | `available_at` ≤ trade-date end; acquisition/verification time never substituted; naive/invalid tz rejected | certification stamp `p` |
| A34 provenance | `provenance_ref` sha256 must resolve to staged payload bytes on disk + exact Decimal OHLCV/volume binding | `source_bytes` dim: 127,777 VERIFIED / 83,534 UNVERIFIED |
| A35 admission authority | approved-key-set membership AND gate approval artifact hash-bound to `approval_sha256` with APPROVED decision + named reviewer | `admission_authenticated` gate |
| A36 price basis | `raw_price_eligible` (VERIFIED, valid raw obs) vs `adjusted_series_eligible` (UNVERIFIED — Agent-4 all 291 verdicts HOLD) | certification dims |
| A37–A38 generation integrity | certification/summaries/manifests bound to generation manifest + canonical file digests; separated readiness states | acceptance report |
| A40–A44 cert security | Decimal-exact comparison, source-byte verification, admission-evidence authentication, record-specific raw-price eligibility, strict tz PIT | `canonical_record_certification_2026-12-02p.csv` |
| A45 consumer acceptance | real DuckDB import, row/hash verification, generation switching, rollback, failure recovery, scanner+backtest rejection | `evidence/consumer_acceptance_2026-12-02p.json` |
| A46 human review | `tools/review_queue.py` individual APPROVE/REJECT/DEFER signing via P154/P166 + keyring | this doc §3 |
| A47 latest deps | PR #48 `24547cd5`, PR #42 `6d466cd2`, PR #50 `323b7ddb`, scanner-pro PR #545 `3cd7bcb9` vendored/pinned | `release_dependency_registry_2026-12-02.json` (27 deps) |
| A48–A58 outstanding | selected values re-extracted from hash-verified source bytes; Decimal-exact OHLCV/volume; missing/NaN/Inf rejected; INCOMPLETE_EVIDENCE/MISSING_SOURCE_ROW/VALUE_MISMATCH never silent-verify | `canonical_record_certification_2026-12-02r.csv` (211,311) |
| generation+digest binding | bundle rejects certification summary with missing/foreign generation_id or canonical digest drift; ledger+summary inside `dataset_sha256`; payload copies live outside the immutable generation with pre/post hash snapshot | `cmd_bundle` guards; tests |
| latest deps | 43-entry registry: Agent-1 `6e3ec5ea`, Agent-4 `52e02cb6`, Agent-6 `96265d39`, Agent-7 `ac828391`, Agent-9 `73dbba6e`, Agent-3 `b9c93a73`, Agent-2 #542/#547, Agent-11 `9885fcdd`; Agent-5 dedup + Agent-10 anomaly preserved as restrictions | `release_dependency_registry_2026-12-02.json` |
| consumer handoff | real DuckDB import/switch/rollback against Agent-9 consumer v3 `73dbba6e` | `consumer_acceptance_2026-12-03.json` |
| PIT timestamps | NPT day boundary, `available_at` ≤ trade-date end; separate pub/acq/verify stamps | certification dims |
| **A59** release-approval authentication | gate approval must be HMAC `p166.v1` attestation verified against external `NEPSE_OPERATOR_KEYRING`; expiry + revocation enforced; forged plaintext APPROVED doc rejected (`attestation_version_unsupported`) | `verify_release_gate`; `TestReleaseGateAuthentication` |
| **A60** individual record binding | approval payload binds request_sha256 + tier report + methodology + expiry + revocation; per-record membership required — approval for record A never authenticates record B | same |
| **A61** conflicting duplicates | duplicate source rows with conflicting values → CONFLICT_QUARANTINE; never last-row selection | `_extract_index` 3-tuple; tests |
| **A62** turnover evidence | `turnover_evidence`: SOURCE_TURNOVER_MISSING vs PRESENT_NOT_CARRIED vs UNVERIFIED — missing ≠ verified | certification ledger |
| **A63** price basis authentication | RAW_UNADJUSTED only when canonical + ALL candidate bases agree AND source row verified; adjusted-relabeled data fails | `price_basis` dim |
| **A64** generation/digest mandatory | bundle rejects summary lacking generation_id or canonical-file digest | `cmd_bundle` guards |
| **A65** immutable generations | certification payload written to `evidence/bundle_payload_<id>/` (outside generation); generation dir hash-snapshot verified unmutated | `cmd_bundle` |
| **A66** evidence bytes required | declared sha256 without accessible bytes → evidence UNVERIFIED, not authenticated | `source_bytes` + review `packages` index |
| **A67** revoked/expired approval | revocation files + `expires_at` enforced in gate auth | `verify_release_gate` |
| **A69** review-ready packages | `review_queue.py packages`: REVIEW_READY requires resolvable evidence bytes + verified hash + exact identity/value check; ≤10 packages per batch (`--offset`); APPROVE signing refuses unresolved evidence/identity/chronology/CA; REJECT/DEFER allowed; audit log per sign | `review_packages_latest.json`, `review_packages_batch2_latest.json` |
| **A70–A76** admission-readiness round | every admission entry point (`release_gate apply`/`apply-records`, `p160` audit, `canonical_release` gate auth) requires p166.v1 HMAC attestation vs external `NEPSE_OPERATOR_KEYRING` + expiry + revocation; owner signing workflow `tools/operator_sign.py` ($0, OS facilities); all 149 requests re-triaged with real byte verification; 211,311/211,311 source_bytes VERIFIED (stamps t/u); per-domain readiness inventory; consumer re-verified @ Agent-9 `8f77d6fe` | `test_admission_security_a70.py` (20 tests); `docs/OPERATOR_SIGNING.md`; `docs/FIRST_RELEASE_PROCEDURE.md`; PR #62 |

## 2. Actual counts (certification stamps `t`/`u`, admission-readiness round)

- Canonical records certified: **211,311** (unchanged candidate set)
- Eligible records: **0**
- `source_bytes`: **211,311 VERIFIED / 0 UNVERIFIED** — NEPSE
  price-volume-history captures recovered the 2025-11-30→2026-11-27
  window; multi-symbol `content[]` payloads extracted with
  `(symbol,date)`-keyed conflict quarantine
- `source_provenance`: **211,311 VERIFIED** — Decimal-exact
  re-derivation from hash-verified bytes for every record
- `raw_price_eligible`: 211,311 VERIFIED; `raw_price_authenticated`: 0
- `price_basis`: 211,311 RAW_UNADJUSTED (canonical+candidate basis
  agreement AND verified source row)
- `turnover_evidence`: 127,777 SOURCE_TURNOVER_MISSING /
  83,534 SOURCE_TURNOVER_PRESENT_NOT_CARRIED / 0 UNVERIFIED
- `ca_clearance`, `point_in_time`, `admission_authority`,
  `adjusted_series`: UNVERIFIED for all records — honest blockers
- Review queue: **146 REVIEW_READY / 1 UNRESOLVED_CHRONOLOGY /
  1 UNRESOLVED_IDENTITY / 1 DUPLICATE_POLICY_REVIEW**; 20 packages
  emitted (2 batches), all DEFER-default; 0 approvals generated
- Bundles at stamps t/u correctly REJECTED by `live_chain` — the
  generation's recorded approval is pre-A70 plaintext; owner-attested
  re-approval required (fail-closed working as designed)

### Prior round counts (certification stamp `2026-12-02r`, superseded)

- Canonical records certified: **211,311** (unchanged candidate set)
- Eligible records: **0**
- `source_provenance`: **173,997 VERIFIED** / 37,314 UNVERIFIED;
  **0 CONFLICT_QUARANTINE** in real data (conflicting duplicate
  source rows quarantine by construction — proven by test)
- `source_bytes`: 173,997 VERIFIED / 37,314 UNVERIFIED
- `raw_price_eligible`: 173,997 VERIFIED / 37,314 UNVERIFIED
- `raw_price_authenticated`: **0 VERIFIED**
- `price_basis` (authenticated): 173,997 RAW_UNADJUSTED /
  37,314 UNVERIFIED — requires canonical+candidate basis agreement
  AND verified source row; adjusted data relabelled raw fails
- `turnover_evidence` (new dim): 127,777 SOURCE_TURNOVER_MISSING /
  46,220 SOURCE_TURNOVER_PRESENT_NOT_CARRIED / 37,314 UNVERIFIED —
  canonical schema carries no turnover field; renamed from
  `turnover` after consumer v3 typed it DECIMAL (real integration
  defect found and fixed)
- `point_in_time`: 0 VERIFIED; `admission_authority`: 0 VERIFIED —
  release-gate approval is now HMAC-attested p166.v1 + external
  keyring; the existing plaintext gate document is correctly
  rejected (`attestation_version_unsupported`)
- Bundle embeds certification ledger+summary in `dataset_sha256`;
  payload copies live OUTSIDE the immutable generation
  (`evidence/bundle_payload_<bundle_id>/`); generation hash-snapshot
  verified unmutated; missing generation_id/digest now rejects

### Prior round counts (stamp `2026-12-02q`, superseded)

- Canonical records certified: **211,311** (unchanged candidate set)
- Eligible records: **0**
- `source_provenance`: **173,997 VERIFIED** — every byte-resolvable
  record re-derived Decimal-exact OHLCV+volume from the original
  staged payload (0 mismatches, 0 missing rows); **37,314 UNVERIFIED**
  (exception_ledger/nepse_official lack staged payloads)
- `raw_price_eligible` (observation validity): 173,997 VERIFIED /
  37,314 UNVERIFIED — no longer unconditional
- `raw_price_authenticated`: **0 VERIFIED** — requires authenticated
  admission authority (absent)
- `point_in_time`: **0 VERIFIED** — `available_at` postdates every
  trade date; NPT (UTC+5:45) day boundary enforced
- `source_bytes`: 173,997 VERIFIED / 37,314 UNVERIFIED
- New reject states proven by tests: VALUE_MISMATCH,
  MISSING_SOURCE_ROW, INCOMPLETE_EVIDENCE, non-finite rejection
- Bundle now embeds certification ledger AND summary in
  `dataset_sha256`; `cmd_bundle` rejects foreign-generation or
  digest-drifted certification summaries

### Prior round counts (stamp `2026-12-02p`, superseded)

- `source_bytes` VERIFIED was 127,777 (chukul only); sharesansar
  staged bytes now resolved via the main-checkout staging path.

- Canonical records certified: **211,311** (unchanged candidate set)
- Eligible records: **0** — blocking dims: `ca_clearance`,
  `point_in_time`, `source_bytes` (83,534 records), `price_basis`
  (RAW_UNADJUSTED), `adjusted_series_eligible`
- `raw_price_eligible=VERIFIED`: 211,311
- `source_bytes=VERIFIED`: 127,777 / `UNVERIFIED`: 83,534
- Authenticated approvals: **0/149** (148 identity + 1 dup policy) —
  `NEPSE_OPERATOR_KEYRING` absent; engine generates none
- Review categories (`review_categories_latest.json`): A
  evidence-complete **147**, B missing-bytes 0, C conflicting 0,
  D unresolved-identity 1, E chronology/CA 0; prioritized first
  batch = 10 requests with per-request reviewer checklist
- Scanner-eligible records: **0**; warmup 50/150/200/252: **0**
- Backtest eligibility: **BLOCKED** (Agent-3 PR #545 gates reject)
- Readiness: BUILD_PASS ✅ / INTEGRITY_PASS ✅ /
  DATA_CERTIFICATION `BLOCKED_NO_ELIGIBLE_RECORDS` / SCANNER_READY
  `BLOCKED` / BACKTEST_READY `BLOCKED` / PRODUCTION_READY `BLOCKED`
  → overall `BLOCKED_PENDING_DEPENDENCIES`

## 3. Human review workflow (A46)

`tools/review_queue.py`:

```
python3 tools/review_queue.py list                      # sections + counts
python3 tools/review_queue.py show <request_id>         # full per-request detail
python3 tools/review_queue.py sign --request-id <id> \
    --decision APPROVE|REJECT|DEFER --reviewer <name> \
    --key-id <k_...> --key-file <outside-repo-key> \
    --rationale "<why>" [--force]
python3 tools/review_queue.py sign --request-id __duplicate_policy__ \
    --decision APPROVE --reviewer <name> --key-id <k_...> \
    --key-file <key> --rationale "<why>" --policy-id <id>
python3 tools/review_queue.py verify                    # re-verify all signed decisions
python3 tools/review_queue.py keyring-init --out <path> # operator setup instructions
```

- Every request displays: request id, symbol, security id, field,
  proposed vs original value, evidence + sha256, restrictions, risk.
- Signing produces the exact P166 `identity_record_approval` /
  `duplicate_admission_policy` envelope verified by the existing
  verifiers — no parallel auth scheme.
- Missing evidence blocks approval (`evidence` empty → refuse).
- Duplicate requests consolidated in
  `evidence/release_review_queue_2026-12-02o.json` with provenance.
- Modified evidence invalidates approvals (payload binds
  `evidence_sha256`/`request_sha256`); revocations enforced via
  `identity_approval_revocations.json` /
  `duplicate_policy_revocations.json`.
- Keyring init: `openssl rand -hex 32` per reviewer; keyring JSON
  outside repo; `export NEPSE_OPERATOR_KEYRING=<path>`.
- Verified end-to-end with a throwaway test key: APPROVED verifies,
  tampered payload → `INVALID_ATTESTATION`, absent keyring →
  `KEY_UNAVAILABLE`. Test artifact removed; no real approvals exist.

## 4. Latest producer integrations (A47/T03)

| Producer | SHA | Artifacts | Status |
|---|---|---|---|
| Agent 4 PR #48 | `24547cd5` | CA consolidated events, normalized events, price-basis reassessment, backward-adjustment engine + consumer test | delivered; 291 verdicts still HOLD |
| Agent 6 PR #42 | `6d466cd2` | final integration, market certification, producer manifest v2, backtest interface | delivered; admitted=0 |
| Agent 7 PR #50 | `323b7ddb` | chronology classification v2 (207 VERIFIED_TIMESTAMP pairs), June-26 reconciliation (267 FULL_MATCH/92 PARTIAL), OC promotion candidates 70,886 rows, backtest contract, review handoff | delivered; review pending |
| Agent 3 PR #545 (scanner-pro) | `3cd7bcb9` | `canonical_data_admission.py`, `historical_segment_eligibility.py` vendored read-only under `vendor/pr545/` | delivered_unmerged |
| Agent 1 PR #46 | `673045ad` | P318 suite vendored; **`p318_june26_record_decisions` + certified/rejected field-request detail artifacts NOT committed** | `blocked` — explicitly recorded |

Outdated deps identified: PR #48 `bb9b97c9`→`24547cd5`, PR #42
`a82bac41`→`6d466cd2`, PR #50 `d2536fd7`→`323b7ddb`. Registry: 27
entries, all artifact hashes verified, `verify_dependencies` clean.

## 5. Consumer acceptance evidence (A56/T04)

**Latest:** `evidence/consumer_acceptance_t05_2026-12-03.json` —
re-executed against Agent-9 consumer **v3 latest head `8f77d6fe`**
(scanner-pro PR #546; script unchanged since `73dbba6e` — head adds
merged PR542/PR547/backtesting-v5/fundamentals context). All 12
steps pass: dry-run evidence validation, synthetic attested
rehearsal, record-level admission rehearsal, generation, dataset
digest, bundle verification, typed import (bundle_r → bundle_s,
20 tables / 549,805 rows, NIMB close `Decimal('191.8')`),
application-level scanner rejection (32 unverified-dimension errors
on real canonical rows), transactional rollback with view
re-pointing, kill -9 interrupted-import recovery (0 partial tables),
and unauthorized promotion rejection (`admitted_records=1`,
payload-sha tamper, post-import `--verify-db` tamper).

**Prior:** `evidence/consumer_acceptance_2026-12-03.json` against
consumer v3 `73dbba6e` — superseded but preserved.

**Prior round:** `evidence/consumer_acceptance_2026-12-02p.json`
against consumer v2 `bda0c10d` + Agent-3 `3cd7bcb9` backtest gates
(`admission_allowed=false`, `status=blocked`) and scanner
`assess()` unverified-dimension errors — superseded but preserved.

## 5b. Latest producer integrations (2026-12-03 refresh)

- Agent-1 PR #55 `6e3ec5ea`: P322 reproducibility handoff + calendar
  certification — Nov 29/30, Dec 1/2 remain NOT_IN_CALENDAR /
  MISSING_EVIDENCE / AWAITING_CALENDAR_OWNER_CERTIFICATION.
- Agent-4 PR #48 `52e02cb6`: clearance **v4** supersedes v2 —
  8,141 = 6,589 NO_CA_COVERAGE_FOR_PERIOD + 1,540
  CA_EVENT_WINDOW_UNVERIFIED + **12** RAW_COMPARABLE (v2's 21 not
  auto-cleared; independently accepted security-period coverage
  still required); C16–C58 matrix; P158 archive handoff/pilot/index.
- Agent-6 PR #54 `96265d39`: market intelligence **v3** suite +
  calendar decision proposals — index-level only.
- Agent-7 PR #50 `ac828391`: final_acceptance_r52_r61
  READY_FOR_INDEPENDENT_REVIEW; 70,886 dispositions reconciled
  (58,779 VERIFIED_OC + 1,813 OC_MISMATCH + 24 NO_REFERENCE +
  10,270 pair-restricted); the 31 pair-integrity dates are
  pair-level rows vs security-level ledger rows — explained, not
  missing; T17 candles (176 files) manifest-pinned in Agent-7 repo.
- Scanner-pro: Agent-9 PR #546 `73dbba6e` consumer **v3**;
  Agent-3 PR #545 `b9c93a73`; Agent-2 PRs #542 `336fcff4` /
  #547 `b6b6e5d7`; Agent-11 PR #549 `9885fcdd`.
- Agent-5 `p321/floorsheet-broker-intelligence` `1c8b76d1`
  unchanged — dedup restrictions preserved. Agent-10 anomaly
  branch `5ad5c2f7` observed (informational).
- Dependency registry: **43 entries**, hashes verified.

## 5c. Prior round integrations (2026-12-02r)

- Agent-4 PR #48 `361e23a0`: v2 field-correction dispositions
  8,141 = 7,749 NO_CA_COVERAGE_FOR_PERIOD + 371
  CA_EVENT_WINDOW_UNVERIFIED + 21 RAW_COMPARABLE (supersedes the
  6,517 clearance; 222 earlier restrictions preserved);
  `p318_june26_record_decisions_a1_673045ad.json` vendored —
  sha256 verified `7cc259d3…65aa`; certified/rejected field-request
  artifacts vendored.
- Agent-7 PR #50 `2aad4286`: strict per-security eligibility ledger
  `t13_security_eligibility_ledger.csv.gz` (60,647 rows); 70,886
  candidates = 58,779 VERIFIED_OC + 1,813 OC_MISMATCH + 24
  NO_REFERENCE + 10,270 pair-restricted; June-26 join: 0
  contradictions (154 P318 time_order_oc + 205 tape order, 340
  VERIFIED_OC / 19 RESTRICTED). Promotion still requires review.
- Agent-1 PR #55 `40397bd6`: P319–P321 continuous ingestion producer
  + `p318_continuous_handoff` (quarantine evidence transfer; nothing
  admitted).
- Agent-6 PR #54 `79cdc59e`: regime/risk engine v2 (research-only,
  index-level).
- Scanner-pro: Agent-3 PR #545 `74cc692c` (backtest v3), Agent-9
  PR #546 `bda0c10d` (consumer v2 — generation pointer, views,
  digests, transactional rollback), Agent-2 PRs #542/#547,
  Agent-11 PR #549. Agent-5 latest `p321/floorsheet-broker-
  intelligence` @ `1c8b76d1` (unchanged; broker-dedup restrictions
  preserved).
- Dependency registry: **35 entries**, all artifact hashes verified.

## 5d. Human-review readiness (2026-12-03)

`tools/review_queue.py packages` — real evidence-byte index over
all accessible stores (repo evidence, P158 captures, scanner raw
evidence): **29 REVIEW_READY / 118 MISSING_SOURCE_BYTES /
1 UNRESOLVED_CHRONOLOGY / 1 DUPLICATE_POLICY_REVIEW**; 10
individually-supported packages emitted to
`evidence/review_packages_latest.json`, each with resolved source
paths, verified artifact hashes, advisory DEFER recommendation and
per-request reviewer checklist. APPROVE signing now refuses when
any declared evidence hash lacks accessible reproducing bytes;
REJECT/DEFER remain available on incomplete evidence; every sign
event appends to `_audit_log.jsonl`.

## 6. Remaining external blockers

- **0 authenticated release approvals** — the existing
  `release_gate_approval.json` is a plaintext document (no HMAC
  attestation envelope) and is correctly rejected; `NEPSE_OPERATOR_KEYRING`
  is absent. `raw_price_authenticated`, `admission_authority` remain
  UNVERIFIED for all 211,311 records; `eligible=0` unchanged.
- 148 identity requests + duplicate policy + 8,348 field corrections
  + 291 disputed candidates + June-26 (267 candidates/18
  corrections/74 holds) + 411 w200 pairs + Agent-7's 207
  VERIFIED_TIMESTAMP pairs and 70,886 OC promotion candidates — all
  await human-signed approvals + `NEPSE_OPERATOR_KEYRING`.
- Agent-4 ex-date evidence for 21 pending-correction symbols (all 291
  price-basis verdicts remain HOLD).
- Agent-5 dedup decision; broker producer still local-only.
- Agent-9 consumer-side adapter merge (consumer tested read-only
  from pinned SHA `73dbba6e`; not weakened).

## 7. Reproduction

```
python3 tools/canonical_release.py certify releases/generations/rel-2026-12-02n --stamp 2026-12-02r
python3 tools/canonical_release.py bundle releases/generations/rel-2026-12-02n --stamp 2026-12-02s
python3 tools/review_queue.py list && python3 tools/review_queue.py packages
python3 tools/review_queue.py verify
# consumer (scanner-pro @ 73dbba6e, PR #546):
python3 scripts/staging_release_refresh.py --manifest <bundle> \
  --payload-dir evidence/bundle_payload_<bundle_id> --import-db <db>
python3 -m unittest discover   # 746 tests
```

No self-approval, no merge, no activation, no production trading.
Status: `BLOCKED_PENDING_DEPENDENCIES`.
