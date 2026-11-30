# NEPSE Master Data

Canonical reference data for the integrated NEPSE Elite AI Scanner project.

This repository owns issuer, instrument, identifier, and effective-dated sector reference data only. It does not own OHLCV or floorsheet history.

See [Master Data Contract v1](docs/MASTER_DATA_CONTRACT_V1.md) for the schema contract, provenance requirements, conflict handling, and approval rules.

**Current state:** contract defined; no stock universe is seeded until source evidence is collected and reviewed.

## Shared validation

See [Shared Validation Registry Integration](docs/SHARED_VALIDATION_REGISTRY_INTEGRATION.md) for the technical validation cache boundary. Runtime caching is deferred until versioned master-data schemas and datasets exist.
