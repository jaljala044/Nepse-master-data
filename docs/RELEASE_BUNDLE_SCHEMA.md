# Release bundle schema v1 (Agent 8 -> Agent 9 staging consumer)

Shared versioned contract between `tools/canonical_release.py bundle`
output and the scanner-pro `scripts/staging_release_refresh.py`
consumer (`deploy/staging-phase1`). Fail-closed on both sides: unknown
schema versions, missing payload hashes, `admission_state != admitted`,
or any production-activation flag are rejected.

## Envelope

```json
{
  "schema": "nepse-release-manifest/2",
  "schema_version": 2,
  "bundle_id": "staging_bundle_<release_id>_<stamp>",
  "kind": "staging_release_bundle",
  "release_id": "rel-YYYY-MM-DDx",
  "generated_at_utc": "ISO-8601",
  "staging_only": true,
  "production_activation": false,
  "research_only": true,
  "activation": {
    "requires_authenticated_release_gate": true,
    "self_activation": "FORBIDDEN"
  },
  "manifest": { "...canonical manifest.json verbatim..." },
  "payload_sha256": {
    "manifest.json": "<sha256>",
    "canonical/ohlcv_2015.csv": "<sha256>",
    "...every file in the generation, relative path -> sha256..."
  },
  "dataset_sha256": "<sha256 over sorted 'path:hash' lines>",
  "record_eligibility": {
    "certification_ledger": "evidence/canonical_record_certification_<stamp>.csv",
    "certification_ledger_sha256": "<sha256>",
    "eligible_records": 0,
    "rule": "a record is consumable only if ALL certification dimensions are VERIFIED; current count is 0 (ca_clearance UNVERIFIED, price_basis RAW_UNADJUSTED)"
  },
  "restrictions": [
    "no BUY signals from uncertified records",
    "research_only partitions are reference evidence, not admitted data",
    "broker_aggregates producer unavailable",
    "identity corrections BLOCKED_APPROVAL pending signed P166 approvals"
  ]
}
```

## Consumer requirements (Agent 9 side)

1. Accept `schema` in `{"nepse-release-manifest/1","nepse-release-manifest/2"}`.
2. Verify every `payload_sha256` entry against staged bytes; reject on
   any mismatch or missing file.
3. Reject unless `dataset_sha256` recomputes over the sorted
   `path:sha256` map.
4. Reject `admission_state != "admitted"` for any partition the consumer
   treats as tradable; `research_only`/`reference_bound` partitions are
   ingestible only into research scopes.
5. Write `.last-applied-<bundle_id>` rollback marker before pointer swap;
   rollback restores previous generation only after full re-verify.
6. `production_activation` must remain `false`; activation is a
   separate human-gated step outside the staging consumer.

## Producer side (this engine)

`canonical_release.py bundle --release <id>` emits the envelope above
with `staging_only=true`, `production_activation=false`, per-file
SHA-256 for every generation file, and `dataset_sha256` binding. The
bundle never fabricates eligibility: `record_eligibility` is copied
from the certification ledger, which currently reports 0 eligible
records.
