# Issue #109 Phase 4 — turnover field mapping, packaging, candidate store

Branch `terminal-devin-p110-20261211`. Review-only: `admitted_records=0`,
`certified=0`, production HOLD, AI/BUY disabled, $0 expenditure.

## What changed

- `tools/historical_gap_audit/issue109_mapping.py` — resolves the missing
  turnover source-field mappings flagged by Phase 3 task 30
  (`SOURCE_LINEAGE_AND_FIELD_MAPPING_REVIEW_REQUIRED`) and emits
  importer-compatible `nepse-turnover-input/v1` manifests.
- `tools/historical_gap_audit/candidate_store.py` — incremental import of a
  verified package into an append-only candidate store with duplicate
  protection and per-batch rollback.
- `test_issue109_mapping.py`, `test_issue109_candidate_store.py` — 12
  regression tests.

## Field mapping resolution

Every input is verified by SHA-256 against the Phase 3
`evidence_manifest.json` receipts, the consolidated-evidence manifest, and the
pinned canonical ledger before any row is read. The universe is the 127,777
`SOURCE_TURNOVER_MISSING` ledger keys; the cohort partition
(104,031 primary / 22,816 reconciled / 930 residual) is re-derived and must
match exactly or the run fails.

| source kind   | amount                  | low/high          | volume              |
|---------------|-------------------------|-------------------|---------------------|
| mathematical  | `candidate_turnover`    | `canonical_low/high` | `canonical_volume` |
| floorsheet    | `reconstructed_turnover`| `reconstructed_low/high` | `reconstructed_volume` |
| direct        | `local_turnover`        | canonical bounds joined by exact key | `canonical_volume` |

Keys in Phase 3 `volume_conflicts.csv` are excluded from the mathematical
source because the candidate/canonical volume basis is disputed; they remain
preserved in the conflict ledger. Rows lacking a complete
amount/low/high/volume mapping are excluded to `excluded_keys.csv` — they are
not dropped silently.

## Generated package (external storage)

`/Volumes/Untitled 2/NEPSE/recovery_reports/issue109_phase4_20261211_pkg/candidate_package/`

- `manifest.json` — `nepse-turnover-input/v1`, sha256
  `caf128925acf4ce06225c49079b87f81dc175905fa8b42283e41b4a4328a5bf3`
- `sources/` — 7 CSVs, 173,011 observations over 123,888 distinct keys
- `excluded_keys.csv` — 3,889 keys with no mappable source fields
  (3,831 `CANONICAL_OR_MATHEMATICAL_HOLD`, 58 `UNMATCHED`)
- `mapping_report.json`, `package_manifest.json` — hash-bound receipts

End-to-end validation: `eligibility_diagnostic.py` was run with the pinned
five-input baseline plus `--owner-corrections` and this manifest
(`issue109_phase4_20261211_run/`). Result: `local_input_status=MANIFEST_PROVIDED`,
123,897 candidate keys, 173,020 observations, 2,991 conflicting keys preserved,
115 `TURNOVER_OUTSIDE_OHLCV_BOUNDS` flags, 0 certified, 0 admitted, all 211,311
ledger rows still BLOCKED.

## Candidate store

`candidate_store.import_package` re-hashes the manifest and every declared
source before parsing (via `turnover_candidates.load_manifest`/`snapshot`).
Dedupe key is `(symbol, security_id, trade_date, source_id)`; identical
re-imports are counted `already_present`, conflicting payloads abort the batch
before any write. `rollback(store, batch_id)` removes exactly that batch's
records and rebuilds the index. Store state records `admitted_records: 0`.

Demo store: `/Volumes/Untitled 2/NEPSE/recovery_reports/issue109_phase4_20261211_store/candidate_store/`
