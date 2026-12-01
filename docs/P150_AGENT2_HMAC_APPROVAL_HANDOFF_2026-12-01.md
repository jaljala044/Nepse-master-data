# P150 Agent-2 HMAC approval handoff — 2026-12-01

Scope: final producer/consumer contract, synthetic verification fixtures, owner
provisioning instructions, and artifact pins for Agent 2. This handoff does not
create approval authorities, sign real decisions, admit records, or activate
production. `admitted_records=0` and `production_activation=false` remain
invariant.

## Verified base

- PR #8 branch: `p150/scanner-reference-export`
- Verified head at handoff start: `6a174e852affade0d1fcb83ae020a306796b1a3d`
- PR state observed: open, draft, `mergeable=true`, `mergeable_state=clean`
- Exact-head CI already green on `6a174e8`: `Master admission checks` run
  `46644180623` — success
- Latest `origin/research/v301-master-admission` observed during handoff:
  `c70732b47f390f8db02bc39f3a1a94db5058c892` (Agent-4 P158 acquisition ledger
  plus P244–P255 work). No PR #8 conflict was confirmed; concurrent work was
  preserved and not merged into this handoff.

## Final contract

Canonical contract: `docs/P150_SCANNER_REFERENCE_PRODUCER_CONSUMER_CONTRACT_2026-12-01.md`

Policy/schema pins:

- `policy_version`: `p150.authorization.v1`
- approval schema: `p150.approval.v1`
- admission manifest schema: `authenticated_admission_manifest.v1`
- quarantine manifest schema: `quarantine_resolution_manifest.v1`
- signature format: `hmac-sha256:<hex>`
- trusted-authority registry: `evidence/approval_authorities.json`

The producer verifies HMAC-SHA256 over canonical JSON
(`sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=True`) of:

```json
{
  "approval_schema": "p150.approval.v1",
  "decision_kind": "authenticated_admission_decision | quarantine_resolution_decision",
  "authority_id": "<approval.authority_id>",
  "key_id": "<approval.key_id>",
  "decision": "<normalized decision fields excluding approval>"
}
```

`authority_id` and `key_id` are inside the signed payload, so an envelope cannot
be re-attributed to another trusted pair.

## Producer / consumer commands

```bash
# Produce manifests from independent decisions (key stays outside the repo)
python3 tools/p150_authenticated_authorization.py \
  --root . --stamp 2026-12-01 \
  --decisions <decisions.json> \
  --approval-key-file <outside-repo-key-file>

# Consume the manifests into scanner reference artifacts
python3 tools/export_scanner_reference_bundle.py --root . --stamp 2026-12-01
```

`--approval-key-file` must resolve outside the repository. A 64-hex file is
decoded as bytes; any other file must contain at least 16 bytes. The
`NEPSE_APPROVAL_KEY` environment variable is the alternative key source.

## Synthetic signed fixtures (no secrets committed)

Generator: `tools/p150_synthetic_approval_fixtures.py`

```bash
python3 tools/p150_synthetic_approval_fixtures.py --out /tmp/p150-agent2-fixtures
```

The generator requires `--out` outside the repository, creates a fresh empty
directory, writes a random 32-byte synthetic HMAC key with mode `0600`, builds a
synthetic authority registry, two source artifacts, one signed admission
decision and one signed quarantine-resolution decision, runs the producer, and
emits `verification_report.json`. It never uses real authority material and
never writes inside the repo.

Executable coverage already committed:

```bash
python3 -m unittest test_p150_authenticated_authorization test_p150_scanner_reference_export -v
```

`test_p150_authenticated_authorization.py` covers untrusted/inactive/expired
authorities, wrong/missing keys, bad signature format, source-hash mismatch,
malformed lifecycle dates, revoked/expired/not-yet-valid/superseded decisions,
duplicate IDs, symbol binding, and quarantine disposition-name rejection.

## Exact verification requirements for Agent 2

A decision may authorize only when all producer checks pass:

1. `kind` is exactly `authenticated_admission_decision` or
   `quarantine_resolution_decision`.
2. `policy_version` is exactly `p150.authorization.v1`.
3. `authorization` is `APPROVED` and `independent_review` is `true`.
4. `security_id` canonicalizes to a positive integer string; `symbol` is
   non-empty and normalized uppercase.
5. Lifecycle interval dates are ISO dates, `valid_from <= valid_to` when both
   exist, and optional `not_before`/`expires_at` are aware timestamps with
   `not_before <= decided_at < expires_at` and `expires_at` in the future.
6. `decided_at` is an aware timestamp not in the future.
7. `source_artifact.path` stays inside the repo root, exists, and its SHA-256
   equals `source_artifact.sha256`.
8. `permitted_use` is in the allowed production set for that decision kind;
   research/release-gate uses cannot authorize.
9. `approval.authority_id`/`key_id` exist in `evidence/approval_authorities.json`,
   the entry is `status=active`, policy/use scopes match, and the authority is
   within `not_before`/`expires_at` and not `revoked_at`.
10. `approval.signature` equals `hmac-sha256:` + HMAC-SHA256 of the canonical
    payload above under the trusted key.
11. Duplicate `decision_id`s are rejected; `supersedes` targets remain in
    `decision_history` but do not authorize.
12. Manifests keep `admitted_records=0` and `production_activation=false`;
    bundle adapter status may become `AUTHORIZED_*_PRESENT` without implying
    canonical admission.

## Owner-facing authority provisioning

1. Generate key material outside the repository, e.g.
   `python3 -c 'import secrets; print(secrets.token_hex(32))'` or
   `openssl rand -hex 32`. Store it in the owner-controlled secret store or an
   outside-repo file with mode `0600`. Never commit it.
2. Add one `evidence/approval_authorities.json` entry keyed by
   `(authority_id, key_id)` with `status="active"`, `policy_versions` including
   `p150.authorization.v1` or `"*"`, `permitted_uses` scoped to the intended
   production uses or `"*"`, and optional validity/revocation bounds.
3. Produce decisions with a separate signing process that knows the same key;
   include `approval.authority_id`, `approval.key_id`, and
   `approval.signature` exactly as specified above.
4. Run the producer with `--approval-key-file` or `NEPSE_APPROVAL_KEY`, then run
   the consumer export. Review `authorized_*_count`, `rejected_*`, and
   `decision_history` before any downstream use.
5. Rotate by adding a new `key_id`, re-signing future decisions, and setting
   `revoked_at` on the old authority entry. Revocation is fail-closed.
6. Stop at the authorization boundary: even valid manifests do not admit
   canonical records or activate production.

## Artifact digests (SHA-256)

| Artifact | SHA-256 |
|---|---|
| `tools/p150_authenticated_authorization.py` | `dca613558fd213bac6319352275d1d62a187a6f38b38988acd33509b2076c54a` |
| `tools/export_scanner_reference_bundle.py` | `2521c26e2df5d80c9d61cc20421a3325692c0a14784dc5080e3109bca6784b55` |
| `tools/p150_synthetic_approval_fixtures.py` | `f3d1e6442a3d551e27e783fff102209e1468ca5fa68bfc03a20f07528ac7e6cc` |
| `test_p150_authenticated_authorization.py` | `dbfb18f2a83aedcc78cc5b3cdddc2fdb80392b81effed79326e90390f684fc73` |
| `test_p150_scanner_reference_export.py` | `b34090c3d9ac840442307cd87485c94d12f8fd34de515e6363748f3f7a5993b3` |
| `docs/P150_SCANNER_REFERENCE_PRODUCER_CONSUMER_CONTRACT_2026-12-01.md` | `f9729e68b10e92d5c9f5d747eb129e5235dc8cae82050ccb7147638f3483de7d` |
| `evidence/approval_authorities.json` | `3580b04361ce82f97db02c9c648d792c6bfc5ade07ed54b133b0eef64d9127e7` |
| `evidence/authenticated_admission_manifest_2026-12-01.json` | `0c163eef0a3a3fbe2763fbd8fb5564976100189802e76d7e03f7cab23a4d0855` |
| `evidence/quarantine_resolution_manifest_2026-12-01.json` | `7e8d369a842d794f4ab5db4c2c92efbd930863b15ba736ece94a9a4e2514b518` |
| `evidence/scanner_reference_bundle_2026-12-01.json` | `240d6e472147a499bbb226ef1be40fc14dc85246c6bd0e0fc9830960c01433d0` |
| `evidence/scanner_security_master_2026-12-01.json` | `344951dd9ae6a46320133bfa01e9d074d68c26628f6f5b0c651afe612d141223` |
| `evidence/scanner_corporate_actions_2026-12-01.json` | `fe4cfd38164fb9ae8927a7d948834154c084792a5cd46c12df2dbef46e9ae658` |

Producer implementation commit for the HMAC boundary:
`4fcaddca5631444e1d34d0cf1e1a150e24c9cede` (`P150: bind approvals to trusted
HMAC authorities`). Verified integration head before this handoff:
`6a174e852affade0d1fcb83ae020a306796b1a3d`.

## Assignment reconciliation

No separate 30-task register file was found in this repository; reconciliation
is recorded here against the visible registers (`docs/NEXT_10_PRIORITY_TASKS_2026-11-29.md`,
`docs/PHASE1_REMAINING_TASKS_STATUS_2026-11-29.md`, P150 docs, PR #8 state, and
CI runs).

| Requirement | Status |
|---|---|
| Resolve latest PR #8 mergeability conflict | `COMPLETED_PREVIOUSLY — VERIFIED` — PR reports `mergeable=true`, `mergeable_state=clean`; no new conflict confirmed |
| Preserve Agents 3/4 concurrent implementations | `COMPLETED` — latest research head observed (`c70732b`) was not overwritten; handoff is additive docs/tooling only |
| Deliver final HMAC approval-authority contract to Agent 2 | `DELIVERED` — contract doc plus this handoff |
| Provide synthetic signed approval fixtures without secrets | `DELIVERED` — `tools/p150_synthetic_approval_fixtures.py` + committed unit fixtures |
| Provide exact verification requirements | `DELIVERED` — section above and contract doc |
| Provide owner-facing provisioning instructions | `DELIVERED` — section above |
| Provide exact artifact digests and producer commit | `DELIVERED` — digest table above |
| Reconcile 30-task assignment register | `DELIVERED HERE` — no dedicated register file found; reconciled in this document |
| Run affected regression tests / exact-head CI only where changes require | `DONE FOR CHANGES` — docs/tooling only; focused P150 suites and prior exact-head CI recorded |
| Do not repeat completed P150 engineering | `RESPECTED` — only handoff artifacts added |
| Do not create authorities or sign real decisions | `RESPECTED` — registry remains empty; fixtures are synthetic/outside repo |
| Never commit HMAC secrets | `RESPECTED` — no key material committed; generator writes key only under `--out` |
| Maintain `admitted_records=0`, `production_activation=false` | `MAINTAINED` |
| No automatic merge or self-approval | `RESPECTED` — PR remains draft/open; no merge performed |
| Stop at independent authorization boundary | `STOPPED` — executable handoff work complete; real approvals remain owner-gated |
