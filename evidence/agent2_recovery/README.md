# Agent 2 recovery evidence and exception registers

This directory preserves the original recovery ZIP and the pinned calendar-extension artifact, plus deterministic HOLD-only derived exception registers.

## Rebuild

```bash
GH_TOKEN=<repo-scoped-token-with-actions-read> python3 tools/build_agent2_exception_registers.py
```

The builder first verifies and reuses the committed ZIP archives. If an archive is absent, it downloads the pinned GitHub Actions artifact, verifies its SHA-256, and preserves it. It then verifies every ZIP member checksum before generating outputs.

## Outputs

- `original_recovery_artifact_16026473973.zip`: original user-designated archive, SHA-256 `2dace52126729886ef6640d833c71a2c6c41ae1fc4a80bd546f664c4cd257a9f`.
- `calendar_extension_artifact_16027706120.zip`: exact pinned calendar/identity extension evidence.
- `identity_exception_register.csv`: 3,623 unresolved identity observations.
- `calendar_review_exception_register.csv`: 320 calendar review observations (258 missing-evidence and 62 exceptional-open).
- `calendar_date_investigation_register.csv`: findings for all six unresolved dates, with evidence grade and remaining primary-source requirements.
- `derived_exception_registers_manifest.json`: pinned input hashes, methodology references, output hashes and fail-closed controls.
- `SHA256SUMS.txt`: checksums for all preserved archives and derived evidence files.

No rows are admitted, no source rows are modified, production remains HOLD and AI/BUY remains disabled.
