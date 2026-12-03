# First canonical release — owner-operated procedure

Status: `BLOCKED_PENDING_OWNER_AUTHORIZATION`. Every step below is
reproducible today; the release cannot complete until the owner
personally performs the signing steps. No agent may generate operator
keys or sign approvals on the owner's behalf.

Financial declaration: $0 additional spend, $0/month, no paid
services, no hardware keys. Signing uses OS facilities +
HMAC-SHA256 (`tools/operator_sign.py`, P154/P166 attestation).

## 0. Prerequisites

- Repo `jaljala044/Nepse-master-data`, branch `agent8/admission-readiness`.
- External operator keyring OUTSIDE the repo (P156 loader refuses
  in-repo keyrings).
- Python 3.11+; no other dependencies.

## 1. Owner key generation (once)

```bash
python3 tools/operator_sign.py keygen \
  --keyring ~/.nepse-operator-keyring.json \
  --key-id owner-2026-12 --scope release_gate,record_approval,policy
```

- Writes `~/.nepse-operator-keyring.json` mode `0600`.
- Backup: copy to offline media; recovery = restore file +
  `chmod 600`. Never commit, never paste into chat.
- `audit` subcommand lists every signing event.

## 2. Human review of the 149-request queue

```bash
python3 tools/review_queue.py packages            # batch 1 (10)
python3 tools/review_queue.py packages --offset 10 # batch 2 (10)
```

Current disposition (post evidence-recovery): **146 REVIEW_READY /
1 UNRESOLVED_CHRONOLOGY (p165-977a2e617a984c74, HBL merger) /
1 UNRESOLVED_IDENTITY (p168-7e65116348d03232, RBBD89) /
1 DUPLICATE_POLICY_REVIEW**. Each package carries resolved source
paths + verified sha256. The owner (or delegated reviewer) decides
APPROVE / REJECT / DEFER per request:

```bash
export NEPSE_OPERATOR_KEYRING=~/.nepse-operator-keyring.json
python3 tools/review_queue.py sign --request-id <id> \
  --decision APPROVE --reviewer "<name>" --expires-at <ISO8601>
```

APPROVE is refused while identity/chronology/CA evidence is
unresolved or source bytes are missing; REJECT/DEFER always allowed.
Decisions append to `evidence/identity_record_approvals/audit_log.jsonl`.

## 3. Release-gate approval (owner signature)

```bash
python3 tools/release_gate.py request --root . --stamp 2026-11-29 \
  --tiers evidence/exception_admission_tiers_2026-11-29.json
python3 tools/operator_sign.py sign-gate \
  --key-file ~/nepse-operator-keys/<signer>.key \
  --keyring ~/.nepse-operator-keyring.json \
  --key-id <k_...> \
  --reviewer "<name>" --rationale "<what was reviewed>" \
  --expires-at <future ISO8601 with timezone> \
  --root .
python3 tools/release_gate.py apply --root . --stamp 2026-11-29
```

`apply` now REQUIRES the p166.v1 attestation envelope + external
keyring + unexpired + unrevoked payload. The existing plaintext
`release_gate_approval.json` is correctly rejected — replace it only
via `sign-gate`.

## 4. Record-level admissions (per approved request)

```bash
python3 tools/p160_record_admission_audit.py --root . \
  --trusted-keys ~/.nepse-operator-keyring.json
```

## 5. Certification + bundle

```bash
python3 tools/canonical_release.py certify releases/generations/rel-2026-12-02n --stamp v
python3 tools/canonical_release.py bundle releases/generations/rel-2026-12-02n --stamp v
```

`bundle` refuses while the live approval chain is unauthenticated
(verified: stamps t/u reject with `live_chain:approval_attestation_unsupported`).
After step 3 the chain authenticates and the bundle ships the
certification ledger + summary bound by digest.

## 6. Consumer import (Agent 9 consumer, research-only)

```bash
# assemble payload dir = generation payload_sha256 paths +
# evidence/bundle_payload_<bundle_id>/certification
python3 scripts/staging_release_refresh.py --manifest <bundle>.json \
  --payload-dir <payload> --dry-run
python3 scripts/staging_release_refresh.py --manifest <bundle>.json \
  --payload-dir <payload> --import-db <db> \
  --expected-digest <dataset_sha256>
```

Verify: `--verify-db`, `--rollback`, kill -9 recovery,
`admitted_records!=0` rejection — all demonstrated in
`evidence/consumer_acceptance_t05_2026-12-03.json`.

## 7. Rollback / abort

- Consumer: `--rollback` restores previous generation views.
- Producer: generations are immutable; a bad bundle is superseded by
  a new stamp — never edited in place.
- Key compromise: add payload/file sha to
  `evidence/release_gate_revocations.json` /
  `evidence/identity_approval_revocations.json`; all dependent
  approvals fail closed immediately.

## Current honest state

- 211,311 canonical records: source_bytes **211,311 VERIFIED**,
  source_provenance VERIFIED (Decimal-exact re-derivation),
  eligible=0 — blocked on ca_clearance, point_in_time,
  admission_authority, raw_price_authenticated (all UNVERIFIED),
  plus the missing owner signature.
- Turnover: 83,534 SOURCE_TURNOVER_PRESENT_NOT_CARRIED /
  127,777 SOURCE_TURNOVER_MISSING — schema carries no turnover field.
- Per-domain readiness: `evidence/domain_readiness_inventory_latest.json`.
