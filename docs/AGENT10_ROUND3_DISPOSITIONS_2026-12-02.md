# Agent 10 round 3 — residual dispositions (N20–N23, N26)

Ledger: `evidence/agent10_correction_request_ledger_v3_2026-12-02.csv`
Consumer: `tools/agent10_downstream_consumer_v3.py` (Decimal arithmetic,
per-(original-source × replacement-lineage) candle reconstruction —
no cross-source field mixing).
Execution: `evidence/agent10_downstream_execution_v3_2026-12-02.json`.

## Population dispositions (1,489 requests)

| Disposition | Count | Meaning |
|---|---|---|
| STAGED_PENDING_APPROVAL | 1,397 | all gates pass; still requires authenticated release-gate approval |
| REJECT_INVALID_GEOMETRY | 21 | reconstructed candle violates high≥low / bounds (per-lineage) |
| INCOMPLETE_EVIDENCE | 65 | original value or verified source bytes missing |
| REFERENCE_ONLY | 6 | pre-2015-01-01, preserved as reference only |

## The 66-vs-65 explanation (exact)

66 requests have empty `original_value`; 65 are INCOMPLETE_EVIDENCE.
The single difference: **SKBBL 2014-09-18 turnover** — pre-2015, so it is
REFERENCE_ONLY rather than INCOMPLETE. Field breakdown of the 66:
60 `turnover` + 6 `volume`, all FAIL-72 verified-field candidates whose
original ledger (ohlcv_exception_recovery_ledger_2026-11-28.csv) does
not carry volume/turnover columns — permanent evidence restriction,
not recoverable from any authorized archive (checked: exception ledger,
sharesansar raw JSON, chukul raw JSON, floorsheet archives).

## 21 invalid-geometry requests

Per-lineage candle reconstruction (original raw candle overlaid only
with same-lineage proposals) rejects 21 OHLC requests where the
proposed candle is internally impossible (e.g. proposed high below
original/proposed close). Each preserved individually in
`non_staged_sample` of the execution artifact.

## 6 pre-2015 reference records

All `lifecycle_eligibility=pre_2015_reference`; preserved, never
production-window eligible.

## Evidence authentication summary (v3)

- `original_source_kind`: RAW_ARTIFACT 1,488 / DERIVED_OR_UNRESOLVED 1
- `replacement_verified`: VERIFIED_BYTES 1,489 / 0 unverified
  (official response bodies verified against scanner raw archive
  SHA-256; sharehub/merolagani/chukul/floorsheet files verified locally)
- `value_mismatch_count`: 0 — recorded originals match raw re-extraction
  under Decimal comparison.
- REVIEW_READY recomputed: **1,418** — same count as v2 but now bound
  to raw artifacts and byte-verified replacements (membership may
  differ; count coincidence verified row-by-row in the v3 CSV).
  Downstream consumer additionally rejects 21 invalid-geometry
  requests → 1,397 staged.

## External blockers (unchanged)

- Authenticated release-gate approval: base-branch plaintext approval
  is NOT authenticated under Agent 8 v3 (no p166.v1 attestation; no
  operator keyring present). See gate-approval matrix artifact.
- 66 original volume/turnover values: absent from all authorized
  archives — permanent restriction pending Agent 1 upstream ledger
  export with those fields.
