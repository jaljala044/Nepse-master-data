# Recovered turnover candidate intake

[Issue #109](https://github.com/jaljala044/Nepse-master-data/issues/109) extends the read-only eligibility diagnostic from #106. The canonical ledger, turnover sidecar and their original pins stay in place. Each source observation is bound to its verified CSV bytes, parsed row ordinal and exact `(symbol, security_id, trade_date)` key. Duplicate identities within a source, orphan keys and attempts to replace source-present turnover cause the run to fail. Different amounts across files remain separate observations.

## Run locally

Use the five pinned baseline inputs and hash arguments from the master-admission workflow. Add `--owner-corrections /path/to/final_9_owner_corrections.csv` for the exact #108 v2 file. Supply `--candidate-output-dir` pointing to a new directory on the authorized external drive. Set the existing diagnostic `--output` and `--summary` under the same external drive, outside the new candidate output directory. Original inputs are opened for reading.

For local data, pass `--candidate-manifest PATH --candidate-manifest-sha256 SHA256`. An authorized operator should map the observed source column names after checking each original file. The tool consumes CSV source snapshots. Any conversion from an archive or database must preserve a separately verified translation receipt before those files can be reviewed. The following example describes the manifest format and uses fictional values.

```json
{
  "schema": "nepse-turnover-input/v1",
  "sources": [{
    "id": "local-residual-v1",
    "path": "candidate-floorsheet.csv",
    "sha256": "replace-with-the-original-file-sha256",
    "rows": 1,
    "columns": {
      "symbol": "symbol", "security_id": "security_id", "trade_date": "trade_date",
      "amount": "turnover_npr", "low": "low", "high": "high", "volume": "volume",
      "control_amount": "control_npr"
    },
    "lineage": "operator-reviewed-lineage-label",
    "basis": "RAW_UNADJUSTED",
    "coverage": "partial",
    "kind": "floorsheet",
    "cohort": "residual",
    "revision": "v1"
  }]
}
```

Paths resolve relative to the manifest. Metadata declares a source's claimed lineage, price basis and session coverage. Independently corroborated and certified counts stay at zero because the importer verifies file bytes and joins, while independent validation remains a separate gate. The optional control amount only tests numerical equality. The comparison reports distinct shared keys and both revisions' equality counts, preserving all observations. Review declared cohort labels against original input data and use the distinct-key count for any coverage statement. One key observed in multiple cohorts is counted once as an overlap. The arithmetic check uses the reported low and high times reported volume. It cannot establish the executed turnover.

The new directory contains the candidate register, row-level observations, and a manifest written last with input and output SHA-256. Keep the observation artifact on authorized storage. The default hosted job uses only the redistributable #108 pin, omits the observations file from the upload and records `LOCAL_INPUT_BLOCKED`. The nine owner values enter as candidates. The KMCDB assertion preserves the raw OHLCV and proposes null prices, zero volume and turnover, and no trading candle. The SINDU conflict and three adjacent repeats remain flagged.

`legacy_source_missing` always refers to the pinned sidecar. `current_candidate_missing` refers to the supplied files in the current run. In the hosted #108-only run this is 127,768. The reported 104,031, 22,816 and 930 cohorts and the 186 versus 16 exact control matches remain unverified until original local inputs are supplied. CA, PIT, adjusted-series, identity, lifecycle and admission gates remain in the #106 diagnostic. Production stays HOLD, AI/BUY disabled, and admissions zero.
