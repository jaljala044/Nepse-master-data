# P157 — Release-Gate Integration, Admission Enforcement & Route Inventory

Date: 2026-12-01 · Branch: `research/v301-master-admission` · `admitted_records=0`

## Route-to-admission inventory

```
                         ┌─────────────────────────────────────────┐
 capture fetch           │  tools/p150_public_source_capture.py    │
 (p150 fetch) ──────────►│  byte-preserving HTTPS, redirect-checked │
                         └──────────────┬──────────────────────────┘
                                        ▼
                         ┌─────────────────────────────────────────┐
 attest (optional)       │  tools/p154_capture_attestation.py      │
                         │  HMAC-SHA256, operator key outside repo │
                         └──────────────┬──────────────────────────┘
                                        ▼
                         ┌─────────────────────────────────────────┐
 assemble                │  p150 assemble → p147.v1 manifest       │
                         │  URL allowlist + attestation verify     │
                         └──────────────┬──────────────────────────┘
                                        ▼
                         ┌─────────────────────────────────────────┐
 intake                  │  p147_capture_intake.py import          │
                         │  path/hash/dup/no-clobber; admitted=0   │
                         └──────────────┬──────────────────────────┘
                                        ▼  evidence/captures/**
 ═══════════ ENFORCEMENT BOUNDARY (P157) ═══════════════════════════
                         ┌─────────────────────────────────────────┐
 release_gate request    │  binds tier-report sha256 → request json │
                         └──────────────┬──────────────────────────┘
                                        ▼
              HUMAN approval artifact (release_gate_approval.json)
              decision=APPROVED + reviewer + decided_at + rationale
                                        ▼
 release_gate apply ────►│  1. verify_approval (sha256-bound)      │
   (ONLY admission path) │  2. _admissible_keys (tier-A only,       │
                         │     assignment CSVs hash-verified)       │
                         │  3. verify_capture_evidence (P156):     │
                         │     every *.fetch.json re-verified with  │
                         │     operator keyring — attested captures │
                         │     must pass or release_state=BLOCKED_* │
                         │  4. emit release_admission_<stamp>.json │
                         └─────────────────────────────────────────┘
```

## Enforcement points

| # | Point | Control |
|---|---|---|
| 1 | `p150 fetch` | https-only, per-hop official allowlist, no userinfo, byte preservation |
| 2 | `p154 attest` | HMAC over all fields + fragment_sha256; key outside repo |
| 3 | `p150 assemble` | provenance URL re-validation, attestation verify, raw hash/size, path confinement |
| 4 | `p147 intake` | fail-closed schema, global dup detection, transactional no-clobber, `admitted_records=0` hard-coded |
| 5 | `p156 verifier` | independent state machine; self-reported VERIFIED never trusted |
| 6 | `release_gate apply` | **P157: mandatory `verify_capture_evidence`** — attested captures verified against `--trusted-keys` keyring at release time; KEY_UNAVAILABLE/INVALID/UNKNOWN_SINGER/PROVENANCE/SOURCE_AUTHORITY/QUARANTINE → `admitted=0` + `release_state=BLOCKED_*` |
| 7 | Human approval | sha256-bound to request; reviewer/decision/timestamp/rationale validated |

## Release states

`BLOCKED_APPROVAL` (no/mismatched approval) · `BLOCKED_AUTHENTICITY`
(attestation/key failures) · `BLOCKED_SOURCE_AUTHORITY` ·
`BLOCKED_PROVENANCE` (payload/content/quarantine) · `BLOCKED_IDENTITY` /
`BLOCKED_LIFECYCLE` (reserved for record-level stages) ·
`ELIGIBLE_FOR_HUMAN_REVIEW` (request emitted) · `APPROVED_FOR_RELEASE` ·
`RELEASED` (admission artifact emitted). No automatic upward transition;
`apply` emits `RELEASED` only after approval + evidence verification.

## What changed in `tools/release_gate.py`

- `apply_gate(root, stamp, trusted_keys=None, captures_root=None)` — new
  evidence-verification stage between key derivation and report emission.
- `verify_capture_evidence()` — loads operator keyring (refuses in-repo),
  runs `p156.verify_tree` over `evidence/captures`, maps blocking states
  to `release_state`, embeds full per-capture decisions + rule version in
  the admission report.
- CLI: `apply --trusted-keys KEYRING.json [--captures-root DIR]`.
- Report `schema_version` → 2; adds `release_state`, `state_transition`,
  `evidence_verification`. All prior checks unchanged and still fail closed.

## Bypass analysis

- **Bulk imports / alternate CLIs:** intake cannot admit (`admitted_records=0`
  enforced + tested); the only admission artifact is `release_admission_*.json`
  from `apply_gate`. No other tool writes admitted records.
- **Direct function invocation:** `apply_gate()` itself runs the evidence
  stage — bypassing the CLI changes nothing (tested).
- **Manifest claims:** `attestation_status`/`signer_key_id` in fragments
  are recorded as `claimed_*`/informational only; trust requires HMAC
  verification under the keyring.
- **Missing keys/evidence:** attested capture + absent keyring →
  `KEY_UNAVAILABLE` → `BLOCKED_AUTHENTICITY`. Unreadable keyring → error.
  Zero captures → verification trivially passes (nothing to trust).
- **Legacy evidence:** `DECLARED_UNATTESTED` never blocks and never
  upgrades — the 4 existing Agent-4 fragments remain research-only.

## Separation of decisions (P157-3)

Authenticity (P156 crypto) → source authority (allowlist) → provenance/
integrity (payload+content hashes) → identity/lifecycle/record-correctness
(existing tier/quarantine logic + human review) → human approval
(sha256-bound artifact) → admission eligibility → release. A verified
capture is evidence for review, never an admitted record; tier-A keys
still require the full human approval chain.
