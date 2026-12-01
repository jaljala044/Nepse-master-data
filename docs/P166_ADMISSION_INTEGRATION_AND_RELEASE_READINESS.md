# P166 — Authenticated Admission Integration & Release Readiness

Date: 2026-12-01 · Branch: `agent3/p166-admission-integration` (stacked
on P165 `25b0f6bc`, draft PR, unmerged) · Agent 3 · `admitted_records=0`

Baseline: PR #43 head `25b0f6bc`. Dedup gate: P158/P162/P164/P165 not
repeated; Agent-1 OHLCV corrections (PR #40), Agent-4 corporate actions,
Agent-5 transaction validation, Agent-6 sector work, Agent-7 chronology
untouched.

## T01 — Existing infrastructure integration

The authenticated admission path already exists and was **reused, not
rebuilt**: `tools/release_gate.py` (P156 capture attestation → P157
release states → P159 record-level approvals bound to
record+evidence+request hashes). The only missing piece was an
identity-domain binding for non-OHLCV records — supplied by
`tools/p166_admission_integration.py` (`p166.identity_record_approval.v1`
contract verified against `evidence/identity_record_approvals/`).

## T02 — Staged↔request reconciliation

`evidence/p166_staged_request_reconciliation_2026-12-01.json`:

- **33 staged rows → 29 REQUESTED** (27 ISIN bindings + ALICL listing +
  ALICL trading-commencement).
- **4 EXCLUDED_NO_REQUEST**: BPCL/CBBL/MNBBL/SADBL
  `listing_trading_date_candidate` — classification-capture metadata
  only, no document-level direct evidence; no request fabricated.
- **1 REQUEST_WITHOUT_STAGED_ROW**: HBL `successor_share_listing` —
  corporate-action evidence domain, transferred to Agent-4; not an HBL
  lifecycle change.

Every staged row and every request has an explicit disposition.

## T03 — Eligibility classes

`evidence/p166_eligibility_classification_2026-12-01.json` (30 requests):

| Class | Count | Records |
|---|---:|---|
| REVIEW_READY | 1 | ALICL `listing_on_nepse` (page+excerpt, verified conversion) |
| EVIDENCE_INCOMPLETE | 27 | all ISIN bindings — value valid, **no effective/assignment date in any source** |
| DEPENDENCY_BLOCKED | 2 | ALICL `share_trading_commencement` (listing-vs-commencement conflict preserved); HBL `successor_share_listing` (Agent-4 domain) |
| INDEPENDENTLY_APPROVED | 0 | no approval artifacts exist |
| CANONICALLY_ADMITTED | 0 | fail-closed |

Integrity validity is reported separately (`integrity_valid` flag) —
valid hashes never imply sufficient factual evidence.

## T04 — Authenticated approval binding (hardened 2026-12-02)

`verify_identity_approval()` now requires an **HMAC-attested**
approval: the approval file is an envelope
`{kind, attestation:{attestation_version:"p166.v1", signer_key_id,
payload, signature}}` where `payload` IS the complete approval
content and `signature` is the P154 `hmac-sha256` scheme over the
canonical payload, verified against the **operator keyring**
(`p156.load_keyring` — keyrings inside the repo are refused; missing
keyring → `KEY_UNAVAILABLE`, unknown signer → `UNKNOWN_SIGNER`, bad
signature → `INVALID_ATTESTATION`). Reviewer authority comes from the
authenticated signer key, not name comparison; reviewer must still be
non-empty, non-agent, and ≠ submitted_by.

The signed payload binds: request_id, request evidence_sha256,
record_key, proposed_value_sha256, **original_value_sha256** (canonical
master row), effective_dates, restrictions, source_hashes,
methodology_version, decision, reviewer, decided_at, rationale.
Additionally: **revocations** (`evidence/identity_approval_revocations.json`
→ `approval_revoked`), **actual source artifact hashes**
(`source_hashes` entries `{path, sha256}` verified against repo files;
bare strings recorded declared-only), stale/altered/incomplete
rejection as before. Unsigned legacy approvals →
`unsigned_approval_not_accepted`. `build_approvals --trusted-keys`
emits attested-envelope PENDING_REVIEW templates that can never
verify; states now include KEY_UNAVAILABLE/UNKNOWN_SIGNER/
INVALID_ATTESTATION.

## T05 — Agent-1 gate interface (PR #40, verified 2026-12-02)

`verify_agent1_bindings()` now computes the check **deterministically
at run time** against a pinned artifact (`--agent1-requests PATH`) —
the earlier hardcoded numbers are gone. Latest run against Agent-1's
`p314_acceptance_requests_2026-12-01.json` (@ `p313/consolidated-
correction`, sha256 `45559aa0…`): **1,352/1,352 bindings checked,
0 mismatches, verified=true** → `evidence/p166_agent1_interface_
verification.json`. His `p150.approval.v1` + P159 `apply-records`
path is compatible; his correction values are unmodified; Agent-6
candidates are not promoted. Result: `VERIFIED` in
`p166_agent_handoffs`.

## T06 — ISIN temporal restrictions

All 27 ISIN candidates preserved with restrictions:
`no_retrospective_identity_assignment`,
`no_historical_isin_continuity_claim`,
`reference_use_only_pending_effective_date_evidence`. Classified
EVIDENCE_INCOMPLETE (not REVIEW_READY) precisely because no effective
date exists in source.

## T07 — Lifecycle dependencies

- ALICL listing (2010-04-16, verified) vs commencement (2010-05-12,
conflicts with NEPSE `tradingStartDate`) — **conflict preserved**,
commencement DEPENDENCY_BLOCKED pending adjudication.
- HBL successor-share evidence → Agent-4 (REQUEST_WITHOUT_STAGED_ROW).
- BPCL/CBBL/MNBBL/SADBL dedicated-circular restriction intact —
  searches not repeated.

## T08 — Release manifests

`evidence/p166_release_manifest_2026-12-01.json` —
`p166.manifest.v1`, binds sha256 of all six source artifacts, per-
record eligibility + approval state + restrictions; `released=0`,
`admitted_records=0`. No signatures generated or simulated.

## T09 — Agent handoffs

`evidence/p166_agent_handoffs_2026-12-01.json`:
- **Agent-2:** 34 admission/feature-eligibility states (30 requests +
  4 excluded candidates); unresolved identities restrict only affected
  securities.
- **Agent-6:** 27 ISIN references, `current_security_reference_only`,
  effective_date_unknown.
- **Agent-1:** interface verification block (above).

## T10 — Register truncation fix (extended 2026-12-02)

`tools/progress_register_update.py` — atomic prepend via flock +
tmp-file/fsync/os.replace; refuses empty entries, sha256-pinned
concurrency (`--expect-sha256`), non-additive writes, and **any loss
of `## ` entry headers**; idempotent on duplicate headers. New:
`baseline` subcommand records sha256 + full header list;
`verify --baseline` proves every recorded header survives;
`prepend --expect-head` pins the containing worktree's git HEAD so
concurrent commits across separate workspaces are rejected. This
register update was written through the tool.

## Agent-8 release interface (T04-acquisition-track)

`evidence/p166_agent8_release_interface_2026-12-02.json` — projects
approved identity records into the `release_admission` view Agent-8's
`canonical_release.py` consumes. Currently `admitted=0, keys=[]`
(fail-closed); keys appear only for HMAC-verified APPROVED records.

## T11 — Tests

`tests/test_p166_admission_integration.py` — 34 tests: attested
approvals (valid/missing-keyring/unknown-signer/forged/tampered/
stale/altered/self/incomplete/revoked/source-hash), unsigned rejection,
template non-verification, eligibility classes, reconcile accounting,
handoffs, manifest zero-release, Agent-1 synthetic binding verifier,
Agent-8 empty fail-closed view, register guard (header preservation,
baseline history verification, expect-head, sha-pin, concurrency).

## Artifacts

`evidence/p166_{staged_request_reconciliation,eligibility_
classification,admission_approvals,release_manifest,agent_handoffs}
{,_2026-12-01}.json`; `tools/p166_admission_integration.py`;
`tools/progress_register_update.py`;
`tests/test_p166_admission_integration.py`.

## Remaining blockers (genuine)

1. Zero `identity_record_approval` artifacts exist — all 30 requests
   await independent human review (no self-approval possible).
2. ISIN effective dates absent from all sources.
3. ALICL commencement date-semantics adjudication.
4. Dedicated listing circulars (NEPSE OAuth) for 4 symbols.
5. HBL successor-share evidence → Agent-4.
