# P150 Scanner Reference Producer-Consumer Contract

Version: `scanner_reference_bundle.v1`
Policy version: `p150.authorization.v1`
Approval envelope schema: `p150.approval.v1`
Stamp under review: `2026-12-01`
Status: `review_only` — no canonical admission and no production activation.

This document is the versioned handoff contract from the master-data producer to
the scanner consumer (Agent 2). It describes artifact schemas, authorization
semantics, rejection conditions, and synthetic fixture expectations. It does not
modify scanner-side consumer code.

## 1. Producer artifacts

| Artifact | Schema | Purpose |
|---|---|---|
| `evidence/authenticated_admission_manifest_<stamp>.json` | `authenticated_admission_manifest.v1` | Record-level independent admission decisions. |
| `evidence/quarantine_resolution_manifest_<stamp>.json` | `quarantine_resolution_manifest.v1` | Record-level quarantine exclusions and resolutions. |
| `evidence/scanner_security_master_<stamp>.json` | `scanner_security_master.v1` | Scanner-shaped temporal security records plus review metadata. |
| `evidence/scanner_corporate_actions_<stamp>.json` | `scanner_corporate_actions.v1` | Normalized corporate-action candidates with effective-dated identity resolution. |
| `evidence/scanner_reference_bundle_<stamp>.json` | `scanner_reference_bundle.v1` | SHA-256-pinned bundle manifest and adapter status map. |

All artifacts are generated under `evidence/` and carry `admitted_records: 0` and
`production_activation: false`.

### 1.1 Current artifact pins for stamp `2026-12-01`

| Artifact | SHA-256 |
|---|---|
| `evidence/authenticated_admission_manifest_2026-12-01.json` | `0c163eef0a3a3fbe2763fbd8fb5564976100189802e76d7e03f7cab23a4d0855` |
| `evidence/quarantine_resolution_manifest_2026-12-01.json` | `7e8d369a842d794f4ab5db4c2c92efbd930863b15ba736ece94a9a4e2514b518` |
| `evidence/scanner_security_master_2026-12-01.json` | `344951dd9ae6a46320133bfa01e9d074d68c26628f6f5b0c651afe612d141223` |
| `evidence/scanner_corporate_actions_2026-12-01.json` | `fe4cfd38164fb9ae8927a7d948834154c084792a5cd46c12df2dbef46e9ae658` |
| `evidence/scanner_reference_bundle_2026-12-01.json` | `240d6e472147a499bbb226ef1be40fc14dc85246c6bd0e0fc9830960c01433d0` |

Current record counts: `authorized_admission_count = 0`,
`authorized_resolution_count = 0`, security-master `record_count` is exported as
review-only, and corporate-action `scanner_record_count = 0` /
`adjustment_eligible_count = 0`.

## 2. Authorization semantics

### 2.1 Evidence tier is not authorization

`evidence_tier`, source labels, release-gate research scope, and scanner-facing
record shape are evidence classifications only. They never authorize production
use by themselves.

Production verification fields are bound to authenticated decisions:

- `stable_id_verified` and `effective_date_verified` are true only when an
  accepted admission decision authorizes the exact `(security_id, symbol)` pair
  and its approved lifecycle interval covers the security-master interval.
- `production_authorized` on scanner attributes is true only when at least one
  accepted admission covers that exact `(security_id, symbol)` interval.
- `admitted_records` remains `0` and `production_activation` remains `false` in
  every artifact; these flags are review-state attestations, not canonical
  admission.

Extracted or copied records must preserve the enclosing review-only status; a
consumer must not infer authorization from nested record fields without the
enclosing manifest status.

### 2.2 Approval trust anchor

Decisions are not self-authorizing. Each decision must carry an `approval`
object:

```json
{
  "authority_id": "...",
  "key_id": "...",
  "signature": "hmac-sha256:<hex>"
}
```

The producer verifies the signature as HMAC-SHA256 over the canonical JSON of:

```json
{
  "approval_schema": "p150.approval.v1",
  "decision_kind": "authenticated_admission_decision | quarantine_resolution_decision",
  "authority_id": "<approval.authority_id>",
  "key_id": "<approval.key_id>",
  "decision": "<normalized decision fields excluding approval>"
}
```

The signing key is supplied outside the repository by `--approval-key-file` or
the `NEPSE_APPROVAL_KEY` environment variable. The key file must be outside the
repository; 64-hex values are decoded as bytes, other values must be at least
16 bytes.

Trusted authorities are listed in `evidence/approval_authorities.json`. Each
entry is keyed by `(authority_id, key_id)` and may constrain `status`,
`policy_versions`, `permitted_uses`, `not_before`, `expires_at`, and
`revoked_at`. Unknown, inactive, expired, not-yet-valid, revoked, policy-mismatched,
or use-mismatched authorities fail closed.

### 2.3 Admission manifest

Each accepted admission binds:

- `decision_id`
- `security_id`
- `symbol`
- `approved_lifecycle_interval` (`valid_from`, optional `valid_to`)
- `evidence_ids`
- `source_artifact` (`path` + `sha256`)
- `reviewer`
- `decided_at`
- `policy_version`
- `permitted_use`
- `authorization` = `APPROVED`
- `independent_review` = `true`
- optional `not_before` / `expires_at` / `supersedes`
- `approval` (`authority_id`, `key_id`, `signature`)

Accepted `permitted_use` values are `security_master_identity`,
`security_master_valuation`, `valuation`, `corporate_action_adjustment`, and
`ohlcv_consumption`. Research-only or release-gate uses cannot authorize
production admission. Revoked (`revoked_at`) or externally superseded
(`superseded_by`) decisions are rejected. A later decision may supersede earlier
`decision_id`s through `supersedes`; superseded decisions remain in
`decision_history` but do not authorize.

Manifests also emit `decision_history` and `superseded_decision_ids` so rejected,
duplicate, expired, and superseded decisions remain auditable without being
authorized.

### 2.4 Quarantine resolution manifest

Each accepted resolution binds:

- `decision_id`
- `independent_decision_id`
- `quarantine_key` (`security_id`, `symbol`, `trade_date`, `price_basis`)
- `original_exception`
- `supporting_evidence_ids`
- `source_artifact` (`path` + `sha256`)
- `reviewer`
- `decided_at`
- `policy_version`
- `permitted_use` (`ohlcv_quarantine_release` or `ohlcv_consumption`)
- `resolution` = `RELEASE_FROM_QUARANTINE`
- `authorization` = `APPROVED`
- `independent_review` = `true`
- optional `not_before` / `expires_at` / `supersedes`
- `approval` (`authority_id`, `key_id`, `signature`)

Disposition names alone are not authorization. A valid resolution still requires
an independent decision, reviewer, timestamp, source digest, trusted approval,
and permitted resolution semantics. No quarantine record is removed unless the
manifest explicitly authorizes that quarantine key.

## 3. Rejection conditions

The producers fail closed and reject or mark unavailable when:

- A lifecycle `valid_from` or `valid_to` is malformed, nonempty but unparsable,
  inverted, or outside the supported date domain.
- A decision lacks `symbol`, canonical `security_id`, evidence IDs, reviewer,
  non-future `decided_at`, or the exact policy version.
- A decision is expired (`expires_at`), not yet valid (`not_before` after
  `decided_at` or in the future), revoked, externally superseded, or superseded
  by a newer accepted decision in the same manifest.
- A decision lacks `approval`, names an untrusted authority, uses an inactive or
  expired authority, mismatches policy/use scope, or has an invalid HMAC
  signature.
- No trusted approval key is available to the producer.
- A source artifact path escapes the repository, is missing, or has a mismatched
  SHA-256 digest.
- `permitted_use` is prohibited, research-scoped, or outside the allowed set.
- Duplicate `decision_id` values appear in one manifest.
- Corporate-action identity cannot be resolved to exactly one security ID for the
  effective date; ambiguous or unresolved identities remain explicitly
  unverified.
- Gregorian conversion would be fabricated for Nepali fiscal-year labels.
- Any artifact hash or schema version does not match the bundle manifest.

## 4. Corporate-action identity contract

Corporate-action candidates are review-only. For each candidate:

- `security_id` is populated only when effective-dated identity resolution
  returns exactly one candidate ID.
- `identity_resolution_status` is one of:
  - `resolved_effective_dated_unverified`
  - `unresolved_missing_symbol_or_effective_date`
  - `unresolved_no_effective_interval`
  - `ambiguous_multiple_security_ids`
- `identity_as_of_date` is the candidate effective date used for resolution.
- `identity_verified` remains false until a separate authorized decision verifies
  the corporate-action identity.
- `adjustment_eligible`, `adjustment_factor_verified`, `scanner_record_eligible`,
  and `production_authorized` remain false.

No adjustment factor is applied. Zeuton BS-year labels remain unresolved unless
a separate Gregorian conversion is independently authorized.

## 5. Bundle adapter status map

| Adapter | Status | Meaning |
|---|---|---|
| `authenticated_admission` | `AUTHORIZED_ADMISSIONS_PRESENT` or `NO_AUTHORIZED_ADMISSIONS` | Manifest state only; still not canonical admission. |
| `quarantine_resolution` | `AUTHORIZED_RESOLUTIONS_PRESENT` or `NO_AUTHORIZED_RESOLUTIONS` | Resolution manifest state only. |
| `security_master` | `review_only` | Export is scanner-compatible but unverified. |
| `corporate_actions` | `review_only` | Candidates only; no adjustments eligible. |
| `quarantine` | `quarantined` | Records remain excluded pending authorized resolution. |
| `source_rights` | `review_only` | Rights evidence is not production authorization. |
| `historical_eligibility` | `review_only` | Eligibility evidence is not production authorization. |
| `release_gate` | `review_only` | Tier-A exception-ledger research approval cannot authorize production use. |
| `sector_membership` | `unavailable` | No canonical sector source exists. |
| `broker_identities` | `unavailable` | No canonical broker identity registry exists. |

## 6. Synthetic fixture expectations for Agent 2

Consumer tests should cover at least:

1. A record with `evidence_tier` primary but no admission decision must not set
   production verification flags.
2. A forged approval missing `source_artifact.sha256`, `symbol`, or
   `independent_decision_id` must be rejected by the producer and ignored by the
   consumer.
3. An approval signed by an untrusted authority, an inactive authority, an
   expired authority, or the wrong key must be rejected.
4. A mismatched source artifact hash must be rejected.
5. Malformed lifecycle dates must reject the record rather than becoming an
   unrestricted interval.
6. Duplicate or conflicting security identities must be excluded.
7. Revoked, expired, or superseded admissions must not authorize current use.
8. An admission for the same `security_id` but a different `symbol`, or a
   different `security_id` for the same `symbol`, must not transfer verification.
9. An admission whose lifecycle interval does not cover the security-master
   interval must not verify the record.
10. Quarantine disposition names without independent decision binding must not
    remove quarantine status.
11. Corporate-action candidates with ambiguous identity resolution must remain
    unverified and adjustment-ineligible.
12. Bundle artifact hash/schema mismatches must fail validation.
13. All artifacts must preserve `admitted_records: 0` and
    `production_activation: false`.

## 7. Producer commands

```bash
python3 tools/p150_authenticated_authorization.py --root . --stamp 2026-12-01 \
  --decisions <decisions.json> --approval-key-file <outside-repo-key-file>
python3 tools/export_scanner_reference_bundle.py --root . --stamp 2026-12-01
```

Without `--decisions`, both manifests are emitted empty with zero authorized
records. The bundle exporter validates artifact presence, schema versions,
statuses, hashes, and eligibility flags during generation.
