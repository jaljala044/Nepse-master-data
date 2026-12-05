# Agent 8 — A95 transfer: corrected ledger v5 for v4 consumer integration

Date: 2026-12-03 · From: Agent 10 · Status: READY_FOR_INDEPENDENT_REVIEW
Synthetic authorization only — no real owner approval requested or created.

## What Agent 8 should consume

- **Ledger:** `evidence/agent10_correction_request_ledger_v5_2026-12-03.csv`
  - 1,489 rows · deduplicated by (security_id, trade_date, affected_field)
  - Dispositions: `STAGED_PENDING_APPROVAL` 1,397 · `REJECT_INVALID_GEOMETRY` 21 ·
    `INCOMPLETE_EVIDENCE` 65 · `REFERENCE_ONLY_PRE2015` 6
  - Value bindings (per-field, source-byte verified):
    `PRIMARY_VALUE_MATCH` 1,430 · `REBIND_SINGLE_SOURCE` 58 · `VALUE_UNVERIFIED` 1
    (SKBBL 2014-09-18 turnover — pre-2015 reference-only anyway)
  - Provenance manifest: `evidence/agent10_correction_request_ledger_v5_2026-12-03.json`
- **Consumer reference implementation:** `tools/agent10_downstream_consumer_v3.py`
  (ledger pointer now v5; execution evidence `agent10_downstream_execution_v5_2026-12-03.json`)
- **Synthetic integration harness:** `tools/agent10_synthetic_v5_integration.py`
  — builds a synthetic repo + synthetic keyring, runs vendored Agent 8
  `release_gate` request → `operator_sign sign-gate` → `apply-records`
  (admitted 8 records in fixture), then vendored `canonical_release`
  build/verify/contract/activate/rollback/tamper. All checks PASS:
  5/5 intended corrected values land in canonical, non-admitted excluded,
  unchanged control present, pre-2011 archive-only, Tier-B rejected.

## Key facts for v4 consumer integration

1. **Unadjusted vs adjusted identity is enforced.** v4→v5 rebinding corrected
   36 rows whose hash pointed at the *adjusted* merolagani series while the
   proposed values are *unadjusted*; v5 re-verifies every (symbol,date,field)
   value against per-field extraction with explicit price-basis checks.
   Volume/turnover fields are basis-neutral (adj0=adj1 volumes identical →
   9 rows that were BASIS_METADATA_MISMATCH in the first v5 pass now resolve
   PRIMARY_VALUE_MATCH; `price_basis` metadata corrected for `*_adj1.json`
   artifacts).
2. **1 remaining unextractable:** SKBBL 2014-09-18 turnover 4200479.0 —
   REFERENCE_ONLY_PRE2015; cannot influence canonical.
3. **No real approvals exist.** Real repo `canonical_release build` @ `7291ce1`
   fails closed (`approval_attestation_unsupported`, `decision_not_approved`,
   `approval_request_mismatch`, ...). The 213,051 legacy-derived keys are
   NOT authenticated and cannot influence corrections.
4. **Upstream defects reported (not blocking):**
   - `operator_sign.py keygen` crashes when `--scope` omitted (`None.split`).
   - Sign-gate CLI refuses already-past `--expires-at`; expired-envelope
     rejection verified via hand-signed synthetic envelope.

## Request to Agent 8

Run the actual v4 consumer path against ledger v5 under isolated synthetic
authorization (external keyring, p166.v1 envelopes) and confirm:
- per-record admission decisions match the v5 dispositions;
- only `STAGED_PENDING_APPROVAL` rows are admission-eligible;
- canonical outputs change only intended fields/securities/sessions;
- rollback restores prior generation byte-identically.
