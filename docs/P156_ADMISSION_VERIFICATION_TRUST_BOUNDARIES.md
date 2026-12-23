# P156 — End-to-End Evidence Trust, Admission Verification & Quarantine

Date: 2026-12-01 · Branch: `research/v301-master-admission` · `admitted_records=0`

## What this closes

P154 gave fetch fragments an HMAC attestation, but **assemble() ran under
the capture pipeline's own trust context**. Nothing stopped a manifest or
fragment from *claiming* `attestation_status=VERIFIED` — the label was
self-reported. P156 adds an **independent admission-side verifier** that
recomputes every trust decision from retained bytes plus an
operator-supplied trusted-key keyring, and never trusts self-reported
status fields.

## Components

### `tools/p156_admission_verification.py`

- `decide --fragment F [--attest A] --trusted-keys KEYS.json [--log L]`
- `batch --fragments-root DIR --trusted-keys KEYS.json [--log L]`

Per capture it: parses the fragment → checks quarantine flags → locates
attestation(s) (auto-detected sibling **plus** explicit `--attest`; two
distinct candidates = duplicate → `INVALID_ATTESTATION`) → resolves the
signer via `signer_key_id` against the keyring → verifies HMAC-SHA256 →
rebuilds the signed payload from current fragment bytes and diffs every
bound field → validates source authority against the official-host
allowlist (request/final URLs + every redirect hop) → validates
response sanity (tz-aware non-future `retrieved_at`, `http_status=200`,
content type) → re-hashes the raw artifact against signed
`sha256`/`byte_size`.

### Decision states (deterministic, fail-closed)

| State | Meaning | Can reach review? |
|---|---|---|
| `ELIGIBLE_FOR_REVIEW` | signature+payload+authority+content all verified, official authority | human review only — **not admission** |
| `VERIFIED_AUTHENTIC` | crypto+integrity OK but non-official authority | review as non-official evidence |
| `DECLARED_UNATTESTED` | no attestation (legacy/pre-P154) | retained, explicitly unverified |
| `INVALID_ATTESTATION` | malformed/tampered/sig mismatch/duplicate | no |
| `UNKNOWN_SIGNER` | `signer_key_id` absent from keyring | no |
| `KEY_UNAVAILABLE` | verification needed, no keyring supplied | no |
| `SOURCE_AUTHORITY_UNVERIFIED` | URL/authority fails allowlist or sanity | no |
| `PROVENANCE_MISMATCH` | signed payload ≠ current fragment | no |
| `CONTENT_HASH_MISMATCH` | raw bytes ≠ signed hash/size | no |
| `QUARANTINED` | `validation_problems` or operator flag | retained, never eligible |

No transition into `ELIGIBLE_FOR_REVIEW` is automatic from any unverified
state; each requires the full check chain to pass in order.

### P154 change: `signer_key_id`

New attestations carry `signer_key_id = "k_" + sha256(key)[:16]` — a
public identifier enabling `UNKNOWN_SIGNER` detection and key-rotation
tracking without exposing key material. Legacy attestations without it
are verified by trial against all trusted keys (documented compat path).

## Key custody & trust boundaries (P156-B)

- **Signing side (capture host):** `NEPSE_CAPTURE_KEY` or `--key-file`
  outside the repo. Signs fragments at fetch time.
- **Verification side (admission host):** `--trusted-keys` keyring JSON
  `{"keys":[{"key_id","key_hex"}]}` supplied by the operator, kept
  outside the repo (in-repo keyrings refused). Contains only keys the
  admission authority chooses to trust — a capture host cannot add its
  own key to the admission keyring.
- **Symmetric-key honesty:** HMAC is symmetric — the same secret signs
  and verifies. "Separation" is procedural (different hosts/envs/keys
  files), not mathematical. Compromise of the signing key lets an
  attacker mint attestations *that still verify* — containment is
  rotation: remove the key_id from the admission keyring, historical
  attestations then report `UNKNOWN_SIGNER` (preserved, not deleted).
- **Asymmetric future option:** if capture hosts must be mutually
  untrusted, replace HMAC with Ed25519 — sign with a private key on the
  capture host, verify with a public key in the admission keyring.
  Deferred: no unnecessary crypto until the operational need exists.
- **CI/secrets:** no real keys in fixtures (test keys are `aa*32`/`bb*32`
  literals), no key material in logs/decision records — only `key_id`.
  GitHub Actions secrets must never be exposed to fork PR workflows.

## Admission-route trace (P156-D)

Every path that can produce authoritative output was traced:

1. **Capture intake** (`p147_capture_intake.py import`) — writes
   `evidence/captures/` batches + index; hard-codes `admitted_records=0`;
   cannot promote. Attestation fields are informational only.
2. **Manifest/fragment claims** — `attestation_status=VERIFIED` in a
   manifest is a *claim*; the P156 verifier ignores it for trust
   (`claimed_attestation_status` is recorded, never acted on).
3. **Release gate** (`tools/release_gate.py`) — the ONLY admission path:
   requires `evidence/release_gate_approval.json` (human decision,
   sha256-bound to the tier report) + `apply` verification. Capture
   evidence cannot reach it; `admitted_records=0` holds
   (`request_sha256_mismatch` currently fails closed).
4. **Exception admission runner** (`tools/run_exception_admission.py`) —
   research classification only; `admitted` stays 0 by construction.
5. **Lifecycle/baseline tools** — read-only evidence consumers; no
   write path to admitted records.

No path bypasses attestation verification because no path admits
capture-derived records at all — review eligibility is the ceiling, and
it now requires cryptographic verification.

## Historical compatibility (P156-E)

`evidence/p156_historical_compatibility_2026-12-01.json` — all 4 existing
fragments (3 NEPSE classification pages + 1 CDSC merger circular,
Agent-4 P153) scanned: **4 × DECLARED_UNATTESTED**, retained, not
upgraded. No P154-attested captures exist in-repo yet; when they do,
they verify only under a keyring containing their `signer_key_id`.

## Decision audit log (P156-G)

`--log` appends JSONL records with `prev_record_hash`/`record_hash`
SHA-256 hash chaining — **tamper-evident, not immutable** (ordinary FS;
no WORM storage claimed). Each record carries rule_version, capture_id,
state, reasons, signer_key_id (never key material), timestamp,
`admitted_records=0`. Decisions are reproducible: same fragment +
attestation + keyring + rule version → same state.

## Tests — `test_p156_admission_verification.py` (25 tests)

Post-sign fragment edits, attestation metadata edits, forged
`VERIFIED` manifest claims, wrong-key/unknown-signer, key rotation,
missing keyring, duplicate attestations, copied attestations, wrong
capture_id in signed payload, unapproved/spoofed URLs, redirect-chain
alteration, future timestamps, malformed JSON, raw-byte swaps,
quarantine, replay, in-repo keyring refusal, hash-chain integrity.

## Residual risks

- Signing-key compromise → forged-but-valid attestations (mitigate via
  rotation + keyring hygiene).
- Keyring is a file — protect like any secret store; HSM/KMS optional.
- `DECLARED_UNATTESTED` legacy evidence remains usable for research but
  can never be `ELIGIBLE_FOR_REVIEW` without re-capture + attestation.
- Authenticity ≠ correctness: an authentic capture of wrong/malicious
  content still requires record-level review — by design.
