# C03 — Authorization conflict security policy review

Date: 2026-12-03 · Scope: Agent 8 release-gate + canonical-release
authorization semantics @`6ce240a7`/`ed9ef0c5` (vendored byte-identical).
Synthetic keys only; no real owner decisions touched.

## Verified semantics (executed, not assumed)

| Concern | Mechanism | Result |
|---|---|---|
| Explicit revocation | `evidence/release_gate_revocations.json` lists approval-file sha256, signed-payload sha256, or request sha256; checked by BOTH `release_gate verify_approval`/`verify_record_approval` path and `canonical_release.verify_release_gate_approval` | REJECTED `approval_revoked` — tested (N35 `test_revoked_key_rejected` part B) |
| Decision ordering | Approval payload binds `request_sha256` = exact tier-report hash at request time; `apply-records` additionally re-hashes the tier report (`tier_report_hash_changed_since_request`) | Stale/forged ordering impossible — wrong request → `request_sha256_mismatch` |
| Approval expiry | `expires_at` mandatory at signing (A77+), enforced in `_payload_dt_errors` → `approval_expired`; `decided_at` must be tz-aware and not future | EXPIRED rejected — tested |
| Stale approval reuse | Same approval cannot verify against a different request (request sha binding) or after tier-report mutation | REJECTED — tested (`test_replayed_approval_rejected`, `test_modified_evidence_after_approval_rejected`) |
| Superseding decisions | `operator_sign` writes APPROVE to the canonical path; REJECT/DEFER write timestamped `operator_decisions/` artifacts that **never displace** an approval. A second APPROVE requires `--force` (explicit operator intent) | Last-writer-wins on the single approval slot; REJECT alone does NOT revoke — revocation requires the revocations file. Tested (`test_conflicting_decision_does_not_silently_override`) |
| Concurrent decisions | No locking/sequence numbers in the approval file; two valid signatures racing → whichever bytes are on disk at `apply` time verify. Both are legitimate owner signatures; ambiguity resolves to filesystem order | Documented limitation — see recommendations |
| Changed evidence | Tier report hash re-verified at apply; canonical `verify_release` re-checks `source_artifacts` hashes + `approved_values_modified` digest recompute at activate/verify | Tamper → `BLOCKED_PROVENANCE` / verify errors — tested |
| Activation after rejection/revocation | `cmd_activate` → `verify_release` re-runs the FULL live chain: manifest digests, admission chain, gate approval authentication, revocation file, frozen admitted-row digests | Revoked/rejected approval → activation fails closed. Generation also carries `stale_generation` rejection vs CURRENT |

## Policy assessment

Fail-closed everywhere tested. Ambiguous authorization cannot admit:
unsigned → rejected; wrong key → rejected; wrong binding → rejected;
expired/revoked → rejected; partial → only signed records release;
non-APPROVED decisions → `decision_not_approved`.

## Semantic gaps / recommendations to Agents 8 & 11

1. **REJECT/DEFER do not revoke a prior APPROVE.** An operator who
   approves then changes their mind MUST also add the payload sha to
   `release_gate_revocations.json`. Recommend Agent 8 document this in
   the operator runbook or add an explicit `sign-gate --revoke` flow.
   (Observed, not a defect — revocation is a separate deliberate act.)
2. **No decision sequencing.** Two APPROVE envelopes can coexist only
   serially (single file slot); there is no monotonic decision counter.
   Acceptable for a single-owner gate; flag if multi-signer quorum is
   ever introduced.
3. **Concurrent apply vs sign race** is filesystem-ordered; no
   compare-and-swap. Low risk for a human-paced owner workflow.
4. Consumer-side note: Agent 3's @c2695417 consumer verifies the p166.v1
   envelope + `decided_at <= decision_cutoff` itself, but does NOT
   consult `release_gate_revocations.json` — revocation enforcement
   relies on producer-side verify. Recommend Agent 3 mirror the
   revocation check (semantic change proposal, not implemented here).

No semantic changes made by Agent 10; real owner decisions untouched.
