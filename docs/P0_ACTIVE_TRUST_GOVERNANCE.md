# INT-008 / P0 active trust governance (review-only)

No production trust identities are provisioned. Production HOLD; AI/BUY disabled; admitted_records=0.

## Ownership and trust boundaries
- Evidence producer supplies original immutable bytes, source commit and record extraction, never an authorization anchor.
- Independent reviewer verifies source identity, original bytes, extracted fields and historical availability.
- Deployment custodian independently provisions the current policy anchor in a separate protected persistent mount. Application and producer identities have no write permission to either trust mount. The anchor must not be restored from application snapshots.
- Release owner and independent Agent 11 approve acceptance separately. Review-only output never grants admission.

## Rotation and revocation
Use a strictly increasing policy_epoch for every policy change, including revocation-only changes. Preserve prior policy and registry bytes and all revocations. Maintain nondecreasing minimum_version; never reuse registry versions for different bytes. Registry filenames are SHA-256 content addressed. Publish new registry bytes first, then policy, then independent anchor; intermediate mismatches intentionally restrict requests. Record old/new exact digests, epochs, registry versions, UTC timestamp, reason, independent reviewer and deployment custodian authorization in an append-only externally protected audit trail. Never restore an older anchor to recover service; issue a forward policy revision. Missing, expired or mismatched configuration fails closed. Separate directory checks do not establish OS permissions or protect against privileged simultaneous rollback of both mounts; deployment qualification must verify these controls. No positive authorization cache; consumers must re-evaluate before use. A race after the last check requires a transactional consumer boundary or fail-closed release hold.

## Agent 6 / Agent 9 integration contract
Call tools.pit_active_trust.review_for_consumer with server-resolved canonical record, source bytes, candidate manifest and pin, producer manifest, independent review, cutoff and release/generation. Do not forward request-provided pins or generation selection as authority. Load candidate pin and generation from server-owned release configuration. Bind active policy and registry digests to decisions, never promote AUTHENTICATED_REVIEW_ONLY to eligibility. All consumer storage and cache paths must enforce the same restrictions. Exercise missing, expired, revoked, tampered and rolled-back registry through real endpoints; scanner, chart, portfolio and backtest remain restricted. This producer adapter is not proof of runtime integration.

## Agent 8 / CA dependencies
PR #101 head 60dd691b96fbac2fd9de5c7cb486e621977067b5: reuse existing mapping; 471 matched and 196 unmatched keys, 24 absent symbols, 901 event entries are producer-reported, not independently revalidated here. Require immutable successor rel-2026-12-07a-data001-successor manifest, hashes, generation binding and dispositions of unresolved source-hash mismatches; never inherit previous admission or fabricate dates. No overlapping changes to PR #101.

## Qualification
Agent 11: retest exact integrated producer and consumer SHAs, deployment ownership/permissions, rollback across restart, rotation, revocation, direct storage and cached results. Keep denominator 40. No self-approval or unauthorized merge. $0 additional expenditure.
