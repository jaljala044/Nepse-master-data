# Shared validation registry integration

Status: contract-only integration. This repository currently defines the master-data contract but has no seeded instrument, issuer, sector, or evidence datasets and no versioned JSON Schema files. A runtime cache consumer is intentionally deferred until those schema artifacts exist.

## Intended use

- Keep this repository as the sole owner of reference/master data schemas and approved reference records; do not copy OHLCV or floorsheet datasets here.
- When versioned schema files are added, deterministic schema/shape checks may use the shared `ValidationRegistry` package owned by `nepse-smc-data`.
- Build the cache key from the exact input-file SHA-256, entity/dataset kind, schema version (including the schema artifact digest), and validator implementation version.
- Use one shared durable registry location/service. Do not create a repository-local SQLite database or commit a live registry database.

## What may and may not be cached

Cache only deterministic technical checks such as JSON/CSV parsing, required-field/type checks, enum validation, referential-integrity checks that use a pinned schema snapshot, and effective-date interval structure checks.

Never treat a cache hit as evidence that:

- a source is authorized or licensed;
- the source record is genuine, current, complete, or independent;
- a sector assignment, identifier, listing date, merger, suspension, or delisting event is historically correct;
- conflicting source records are resolved;
- an entity or attribute is approved for downstream use.

Source authorization, raw-evidence provenance, effective-date adjudication, conflict review, reviewer identity, approval state, and deployment admission must be evaluated independently on every import/release. A schema or validator change must invalidate the relevant technical cache entries.

## Current gate

No runtime package dependency or cache database is added here because there are no schema/data artifacts to validate yet. Once the first versioned schemas and tests are committed, add a focused CI job that installs the shared package from a reviewed immutable SMC commit and tests schema-version invalidation. Until then, this repository is connected through the integration contract only, not runtime execution.

## Upstream package

The current reviewed implementation is in `jaljala044/nepse-smc-data` PR #85, commit `3c42c510d10b73f332324be7019f0b2d45beb6ef`. Pin an immutable reviewed commit when a runtime consumer is introduced; never install from a floating branch.
