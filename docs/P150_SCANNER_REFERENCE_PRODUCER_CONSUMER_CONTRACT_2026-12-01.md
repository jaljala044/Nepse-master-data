# P150 Scanner Reference Producer-Consumer Contract

Version: `scanner_reference_bundle.v1`  
Policy version: `p150.authorization.v1`  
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

## 2. Authorization semantics

### 2.1 Evidence tier is not authorization

`evidence_tier`, source labels, release-gate research scope, and scanner-facing
record shape are evidence classifications only. They never authorize production
use by themselves.

Production verification fields are bound to authenticated decisions:

- `verified_security_identity` is true only when an accepted admission decision
  authorizes `security_identity` for that `security_id`.
- `verified_stable_id` is true only when an accepted admission decision authorizes
  `stable_id` for that `security_id`.
- `effective_date_verified` is true only when an accepted admission decision
  authorizes `effective_date` for that `security_id`.
- `production_authorized` is true only when the record has at least one accepted
  authorized admission decision.

Extracted or copied records must preserve the enclosing review-only status; a
consumer must not infer authorization from nested record fields without the
enclosing manifest status.

### 2.2 Admission manifest

Each accepted admission binds:

- `security_id`
- `symbol`
- `lifecycle_interval` (`valid_from`, optional `valid_to`)
- `evidence_ids`
- `source_artifact` (`path` + `sha256`)
- `independent_decision_id`
- `authorized_reviewer`
- `approved_at`
- `policy_version`
- `permitted_use`
- optional `supersedes` / `superseded_by`
- optional `revoked_at` / `revocation_reason`

Accepted statuses are `APPROVED` or `AUTHORIZED`. Rejected decisions are listed
under `rejected_admissions` with explicit reasons. Revoked decisions are rejected.

### 2.3 Quarantine resolution manifest

Each accepted resolution binds:

- `exception_id`
- `security_id` / `symbol`
- `resolution_kind`
- `supporting_evidence_ids`
- `source_artifact` (`path` + `sha256`)
- `independent_decision_id`
- `authorized_reviewer`
- `approved_at`
- `policy_version`
- `disposition`

Disposition names alone are not authorization. A valid resolution still requires
an independent decision, reviewer, timestamp, source digest, and permitted
resolution semantics. No quarantine record is removed unless the manifest
explicitly authorizes that `exception_id`.

## 3. Rejection conditions

The producers fail closed and reject or mark unavailable when:

- A lifecycle `valid_from` or `valid_to` is malformed, nonempty but unparsable,
  inverted, or outside the supported date domain.
- Duplicate `security_id` records or conflicting lifecycle intervals exist for
  the same identity.
- A security identifier cannot be canonically resolved.
- An admission decision lacks required binding fields, has a mismatched source
  digest, is self-approved where prohibited, is revoked, superseded incorrectly,
  or uses an unknown `permitted_use`.
- A quarantine resolution lacks `independent_decision_id`, `authorized_reviewer`,
  `approved_at`, `source_artifact`, or valid `disposition`.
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
2. A forged approval missing `source_artifact.sha256` or `independent_decision_id`
   must be rejected by the producer and ignored by the consumer.
3. A mismatched source artifact hash must be rejected.
4. Malformed lifecycle dates must reject the record rather than becoming an
   unrestricted interval.
5. Duplicate or conflicting security identities must be excluded.
6. Revoked or superseded admissions must not authorize current use.
7. Quarantine disposition names without independent decision binding must not
   remove quarantine status.
8. Corporate-action candidates with ambiguous identity resolution must remain
   unverified and adjustment-ineligible.
9. Bundle artifact hash/schema mismatches must fail validation.
10. All artifacts must preserve `admitted_records: 0` and
    `production_activation: false`.

## 7. Producer commands

```bash
python3 tools/p150_authenticated_authorization.py --root . --stamp 2026-12-01
python3 tools/export_scanner_reference_bundle.py --root . --stamp 2026-12-01
python3 tools/export_scanner_reference_bundle.py --root . --stamp 2026-12-01 --validate-only
```

The producer emits manifests first; the bundle validator then checks artifact
presence, schema versions, statuses, hashes, and eligibility flags.
