# Agent 10 → Agent 11: L5 final acceptance submission (N27–N37)

Date: 2026-12-03 · Branch: `agent10/l5-production-consumer-qualification`
Baseline: `23eaa1d302f8b188f609ae08b003fc485bb239c1` (frozen, unchanged)

## Requirement matrix

| Req | Status | Evidence |
|---|---|---|
| N27 unadjusted-series identity | READY_FOR_INDEPENDENT_REVIEW | ledger v5: PRIMARY 1,430 / REBIND 58 / UNVERIFIED 1; adjusted-only & ambiguous matches rejected |
| N28 unextractable restriction | READY_FOR_INDEPENDENT_REVIEW | SKBBL 2014-09-18 turnover VALUE_UNVERIFIED, pre-2015 reference-only |
| N29 supporting-source provenance | READY_FOR_INDEPENDENT_REVIEW | 58 REBIND_SINGLE_SOURCE rows carry per-field provenance; semantic basis documented |
| N30 synthetic consumer integration | INTEGRATION_PASS | `agent10_synthetic_v5_integration` + `agent10_l5_production_consumers` (below) |
| N31 delivery integrity | READY_FOR_INDEPENDENT_REVIEW | `agent10_l5_delivery_audit_2026-12-03.json`: 459 artifacts hashed, 0 dup groups, 0 secret findings, 0 hash errors; PR #67 description updated |
| N32 canonical release integration | INTEGRATION_PASS (synthetic) | vendored Agent 8 @6ce240a7 PR #74; full pipeline below |
| N33 turnover sidecar | READY_FOR_INDEPENDENT_REVIEW | `agent10_l5_turnover_reconciliation_2026-12-03.json` — all checks pass |
| N34 impact analysis | READY_FOR_INDEPENDENT_REVIEW | `agent10_l5_correction_impact_2026-12-03.{json,csv}` — research simulation |
| N35 approval security | SYNTHETIC_TEST_PASS | `test_agent10_approval_security_l5.py` 10/10 |
| N36 production consumer acceptance | INTEGRATION_PASS (synthetic) / BLOCKED_EXTERNAL (real) | `agent10_l5_production_consumers_2026-12-03.json` |
| N37 this submission | READY_FOR_INDEPENDENT_REVIEW | this document |
| N38 owner review package | READY_FOR_INDEPENDENT_REVIEW | `agent10_l5_owner_review_package_2026-12-03.{csv,json}` — unsigned, DEFER default |

## N32/N36 — actual pipeline executed (@6ce240a7, vendored byte-identical)

Synthetic root + synthetic external keyring; REAL corrected values from
ledger v5 (5 admitted corrections):

`release_gate request → operator_sign keygen/sign-gate → apply →
canonical_release build → verify → contract → certify → bundle →
acceptance → gaps → decision → activate A → build B → activate B →
status → rollback B→A → status → tamper → verify`

Results (`evidence/agent10_l5_production_consumers_2026-12-03.json`):
- corrected values in canonical: **5/5**, only intended keys
- `session_date == trade_date` on every canonical row (N32 schema check)
- not-admitted corrected key excluded; unchanged control present
- 2011–2014 excluded window honored; pre-2011 → archive partition
- Tier-B never admitted; tampered canonical byte → verify REJECTS
- real two-generation rollback B→A verified via CURRENT/PREVIOUS
- certify ran: eligible_records=0 for synthetic provenance (honest —
  synthetic refs can't verify real source bytes; Agent 8's own
  `rehearsal --emit` covers the eligible path)
- contract report ok; acceptance/gaps/decision artifacts emitted

## Real-repo unauthorized-block proof

`canonical_release build` on the actual repo @6ce240a7 →
`ok:false`, errors: `approval_attestation_unsupported,
decision_not_approved, approval_request_mismatch, decided_at_invalid,
missing_reviewer`. The legacy 213,051 keys cannot influence canonical
corrections. `admitted_records=0` unchanged.

## N35 — approval security (10/10, synthetic keys only)

wrong signing key → `unknown_signer_key_id` · expired →
`approval_expired` · replayed (new request) → `request_sha256_mismatch` ·
modified tier report → `tier_report_hash_changed_since_request` ·
wrong-request binding → `request_sha256_mismatch` · cross-env reuse →
`request_sha256_mismatch` · revoked key (keyring removal +
payload revocation) → rejected · partial approval → exactly 1/3
RELEASED, 2 BLOCKED_APPROVAL · conflicting REJECT artifact does NOT
silently override APPROVE (revocation requires revocations file —
documented semantics) · unauthorized activation → fails.

## N33 — turnover sidecar

Vendored byte-identical from Agent 8 @6ce240a7; sha256 matches Agent
8's own t03 manifest (`ff5787…`, `161b91…`). 83,534 sidecar rows, 0
duplicate keys, 0 bad decimals/dates/negatives; 8,947 corroboration
rows all EXACT_AGREE, 0 mismatches. Ledger v5 reconciliation: **0
staged turnover corrections** (all 60 turnover requests are
INCOMPLETE_EVIDENCE), 54 staged volume corrections with 0 key overlap
against certified turnover and 0 identity mismatches. Missing values
stay unavailable — no fabricated rows.

## N34 — impact analysis (research simulation)

1,167 affected candles / 247 symbols / 1,418 staged corrections:
- geometry: **708 fixed / 453 unchanged / 0 broken** (BEFORE =
  original erroneous values reintroduced; AFTER = proposed)
- indicator deltas nonzero on **55 candles** (close/volume MA-20,
  ret5/ret20 at horizons +0/+1/+5/+20/+60)
- 6 MISSING_BASE_ROW (dates absent from chukul research series)
- downstream: Wyckoff/VSA + SMC flagged AFFECTED where price/volume
  fields change; sector/market breadth AFFECTED; broker footprint,
  scanner signals, backtests = NOT_COMPUTABLE_FROM_OHLCV (require
  their own datasets — honestly not fabricated)

## N38 — owner review package

`agent10_l5_owner_review_package_2026-12-03.csv`: **1,397 records**,
sha256 `c305fab1…`, all `decision=DEFER` default, APPROVE/REJECT/DEFER
options, full provenance columns (both source hashes, value binding,
calendar/chronology/lifecycle, CA restrictions, rationale, impact
reference). UNSIGNED — no approval created. Distinct from Agent 8's
human-review cohort.

## Remaining blockers (owners)

- Real owner p166.v1 approval + external keyring → Agent 8 / owner
- PR merges (#56/#67 lineage, Agent 8 PRs) → owner
- Primary NEPSE notices, official OHLC backfill → Agent 1
- Production consumers on real data → blocked until real admission

No fabricated evidence, no self-approval, no production activation.
