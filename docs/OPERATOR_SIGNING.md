# Operator Signing Runbook — zero-cost authenticated admission

Everything below uses only open-source tooling already in this repo
(Python `secrets`/`hmac`, HMAC-SHA256 via the P154/P166 scheme). No
hardware keys, no paid services, no network calls. **Additional spend:
$0.**

Private keys are never committed, never transmitted, never printed by
the tools. All key material lives outside the repository.

## 1. One-time key generation (owner only)

```bash
# choose a directory OUTSIDE this repo, e.g. ~/nepse-operator-keys
mkdir -p ~/nepse-operator-keys && chmod 700 ~/nepse-operator-keys

python3 tools/operator_sign.py keygen \
    --out-dir ~/nepse-operator-keys \
    --signer "<your-name>" \
    --scope release_gate_approval,release_record_approval,\
identity_record_approval,duplicate_admission_policy
```

This creates:

- `~/nepse-operator-keys/<signer>.key` — 32-byte CSPRNG key, mode `0600`
- `~/nepse-operator-keys/keyring.json` — trusted-key registry
  (`key_id`, `key_hex`, `signer`, `scopes`), mode `0600`

`key_id` = `k_` + sha256(key)[:16] — a public identifier; the key
itself is never displayed.

Then, in every shell that runs admission tooling:

```bash
export NEPSE_OPERATOR_KEYRING=~/nepse-operator-keys/keyring.json
```

## 2. Authorization scope

Each keyring entry declares `scopes` — the approval kinds it may sign:

| scope | artifact |
|---|---|
| `release_gate_approval` | `evidence/release_gate_approval.json` |
| `release_record_approval` | `evidence/record_approvals/<sha>.json` |
| `identity_record_approval` | `evidence/identity_record_approvals/<id>.json` (via `tools/review_queue.py sign`) |
| `duplicate_admission_policy` | `evidence/duplicate_admission_policy_approval.json` |

`operator_sign.py` refuses out-of-scope signing. Verification trusts
keyring membership — remove a `key_id` from `keyring.json` to revoke a
signer everywhere at once.

## 3. Backup and recovery

- Back up `*.key` + `keyring.json` **together** to encrypted offline
  media (e.g. an encrypted disk image / encrypted USB). The keyring
  alone is useless without the `.key` files; the `.key` files alone
  are useless without the keyring entry.
- Recovery: restore both files to the same directory, re-export
  `NEPSE_OPERATOR_KEYRING`, and confirm with a dry verification:
  `python3 tools/review_queue.py verify` (reports keyring state).
- Losing the key means previously signed approvals cannot be
  re-created — signatures are not re-issuable. Keep the backup.
- Rotation: run `keygen` again for a new `key_id`, move the old entry
  out of `keyring.json` (or add its sha to the relevant
  `*_revocations.json`), and re-sign outstanding approvals.

## 4. The non-circular release workflow

Order matters — each artifact binds only hashes that already exist:

```bash
# 1. REQUEST — binds the tier report sha256
python3 tools/release_gate.py request --root . \
    --stamp <stamp> --tiers evidence/exception_admission_tiers_<stamp>.json

# 2. GATE APPROVAL — owner signs (payload binds tier sha +
#    methodology release_gate.v1; admission does NOT exist yet)
python3 tools/operator_sign.py sign-gate \
    --key-file ~/nepse-operator-keys/<signer>.key \
    --keyring  $NEPSE_OPERATOR_KEYRING \
    --key-id   <k_...> \
    --reviewer "<your-name>" \
    --rationale "<what was reviewed>" \
    --expires-at 2026-12-31T00:00:00+00:00

# 3. RECORD APPROVALS — one per tier-A record (apply-records path)
#    compute record_sha256/evidence_sha256/request_sha256 with
#    tools/release_gate.py helpers, then:
python3 tools/operator_sign.py sign-record \
    --key-file ... --keyring ... --key-id ... \
    --reviewer "<your-name>" --rationale "<why>" \
    --expires-at 2026-12-31T00:00:00+00:00 \
    --record-sha256 <rsha> --evidence-sha256 <esha> \
    --request-sha256 <tier_sha>

# duplicate-counting policy (scope duplicate_admission_policy):
python3 tools/operator_sign.py sign-policy \
    --key-file ... --keyring ... --key-id ... \
    --reviewer "<your-name>" --rationale "<why>" \
    --expires-at 2026-12-31T00:00:00+00:00 \
    [--policy-id <id>]

# 4. APPLY — verifies signatures + bindings, emits the admission
#    artifact which records approval_sha256 (closing the cycle)
python3 tools/release_gate.py apply-records --root . --stamp <stamp> \
    --trusted-keys $NEPSE_OPERATOR_KEYRING
#   (or `apply` for the batch tier-A keys path)

# 5. CERTIFY — canonical_release verifies the whole chain:
#    attested approval + admission artifact + tier report + keyring
python3 tools/canonical_release.py certify <generation> --stamp <s>
```

Identity/lifecycle requests use the same key via
`tools/review_queue.py sign` (P166 `identity_record_approval`
envelope); the duplicate-counting policy via
`tools/operator_sign.py sign-policy` (or
`review_queue.py sign --request-id __duplicate_policy__`).

## 4a. Decisions other than APPROVE

Every `sign-*` command accepts `--decision APPROVE|REJECT|DEFER`
(default `APPROVE`) and **requires** `--expires-at` (ISO-8601 with
timezone, must be in the future), `--reviewer` and `--rationale`.

- `APPROVE` writes the canonical approval artifact
  (`release_gate_approval.json`, `record_approvals/<sha>.json`,
  `duplicate_admission_policy_approval.json`).
- `REJECT`/`DEFER` write a signed, timestamped record under
  `evidence/operator_decisions/` — they never create or overwrite an
  approval. To withdraw a previously signed approval, revoke it per
  §5 or re-sign `APPROVE` with `--force` after re-review.

Review the local signing log at any time:

```bash
python3 tools/operator_sign.py audit --root .
```

### 4b. Local human-review interface (optional)

For reviewing the packaged requests without editing JSON by hand:

```bash
export NEPSE_OPERATOR_KEYRING=~/nepse-operator-keys/keyring.json
python3 tools/human_review_server.py     --key-file ~/nepse-operator-keys/<signer>.key
# open http://127.0.0.1:8777/
```

Localhost-only, stdlib-only. Lists all `review_packages_batch*`
packages with verified evidence hashes; each request page shows
original vs proposed values, source evidence, restrictions and a
signing form (APPROVE/REJECT/DEFER, default DEFER). Decisions go
through `review_queue.py sign` with your key file — the server never
sees key material.

## 5. Revocation

- **Signer**: remove `key_id` from `keyring.json` (or delete the
  `.key` file) — every approval it signed stops verifying
  (`unknown_signer_key_id`).
- **Gate approval**: add the approval file's sha256 or payload sha256
  to `evidence/release_gate_revocations.json`
  (`revoked_approval_sha256` / `revoked_payload_sha256`).
- **Record approval**: evidence change invalidates it
  (`evidence_sha256_mismatch_stale_approval`); there is no separate
  record-revocation file — issue a new decision only after review.
- **Identity approval**: `evidence/identity_approval_revocations.json`
  (`request_id` or `approval_sha256` entries).
- **Duplicate policy**: `evidence/duplicate_policy_revocations.json`
  (`revoked_request_sha256`).

## 6. Rules

- Never commit `*.key` or `keyring.json`. `.gitignore` covers repo
  paths; the tools additionally refuse in-repo paths.
- Never paste key material into chat, tickets, or artifacts.
- Every sign-* command is an explicit individual human decision —
  there is no batch or blanket signing path.
- Synthetic test keys (`openssl rand -hex 32` throwaways) are for
  tests only; real approvals require the owner's real key.
