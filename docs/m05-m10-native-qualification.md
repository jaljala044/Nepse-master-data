# M05-M10 native DuckDB qualification

This isolated CI qualification adds native DuckDB coverage for the observed
v4.4 reduction schema. All test databases and rows are synthetic.

## Scope

- Verify the DuckDB Python package is installed in hosted CI.
- Create a temporary synthetic database using the observed table and column
  names: `done`, `meta`, `provenance`, `_conflict_keys`, `_v44_steps`,
  `_v44_identity`, and `source_check`.
- Verify read-only opening, schema introspection, checkpoint counts,
  provenance joins, conflict inventory, partition evidence and identity data.
- Prove a read-only connection rejects writes.
- Run the repository's existing schema tests in the same job.
- Reject any failed or skipped tests; preserve the log as a workflow artifact.

## Execution

The workflow runs on pull requests touching the qualification test/workflow
or by manual `workflow_dispatch`. It installs pinned DuckDB 1.4.3 and
jsonschema on a GitHub-hosted Ubuntu runner.

## Safety boundary

This CI job does not mount or download the external NEPSE disk, open any
production DuckDB/SQLite database, read historical source files, alter
canonical datasets, admit records, or delete files. It tests interface and
read-only behavior against synthetic fixtures only.

A passing CI run is not production catalog certification, original-byte
verification, market-data semantic validation, or canonical admission.
Actual catalog/source reconciliation remains a separate gated activity.
M10 cleanup remains disabled.
