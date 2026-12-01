# P150 — Scanner reference export bundle

**Status:** implemented, review-only (`admitted_records=0`, `production_activation=false`)
**Branch:** `p150/scanner-reference-export`
**Tool:** `tools/export_scanner_reference_bundle.py`
**Evidence:** `evidence/scanner_reference_bundle_2026-12-01.json`, `evidence/scanner_security_master_2026-12-01.json`, `evidence/scanner_corporate_actions_2026-12-01.json`, `evidence/authenticated_admission_manifest_2026-12-01.json`, `evidence/quarantine_resolution_manifest_2026-12-01.json`, `evidence/approval_authorities.json`

This export adapts committed master-data evidence into scanner-facing reference artifacts. It does not admit records, activate production data, or fabricate missing canonical sources.

## Verification

- Local: `python3 -m unittest discover -p 'test_*.py'` — 596 tests OK on merged head `dad9821` (2026-12-01).
- CI: exact-head `Master admission checks` run `46643671775` succeeded on `dad9821`.
- Remaining blockers: `evidence/approval_authorities.json` is intentionally empty, so no HMAC approval can verify until owner-provisioned authorities are added; authorized admission/quarantine-resolution counts remain zero; external blockers (primary debut/relisting notices, official historical OHLC backfill, authenticated NEPSE endpoints, human release-gate decisions) are unchanged.

## Outputs

| Artifact | Contents | Status |
|---|---|---|
| `scanner_security_master_*.json` | 281 security-master records in scanner `temporal_registry` shape plus master-data attributes | `review_only` |
| `scanner_corporate_actions_*.json` | 6,501 normalized corporate-action candidates from reviewed secondary, zeuton, and suspect-register inputs | `review_only` |
| `scanner_reference_bundle_*.json` | Deterministic manifest with SHA-256-pinned artifacts and adapters | `review_only` |

## Adapter states

- `security_master`: `review_only`. Only primary NEPSE/CDSC evidence tiers can set `stable_id_verified`/`effective_date_verified`; current evidence maps verified-primary Nepalstock notices to `secondary_notice`, so no identity resolves as primary.
- `corporate_actions`: `review_only`. All candidates have `adjustment_eligible=false`, `adjustment_factor_verified=false`, and `scanner_record_eligible=false`. Zeuton BS-year labels remain `unresolved_nepali_fy_label`; no Gregorian conversion or factor fabrication is applied.
- `quarantine`: `quarantined`. Year-partitioned `quarantine/ohlcv_quarantined_*.csv` files plus the P0-841 investigation are SHA-256 pinned.
- `source_rights`: `review_only`. `manifests/source_registry.csv` license statuses are preserved; every entry has `rights_cleared=false` and `admission_allowed=false`.
- `sector_membership`: `unavailable` (`no_canonical_sector_membership_source_in_master_data`). Candidate index sources are listed but no assignments are exported.
- `broker_identities`: `unavailable` (`no_verified_broker_identity_registry`). Broker codes remain execution channels, not verified entities.
- `historical_eligibility`: `review_only`. References `segment_eligibility_2026-11-29.{json,csv}`.
- `release_gate`: `review_only`. References the existing release-gate files but scopes them to exception-ledger Tier-A research only; `canonical_security_master_admission=false`.
- `authenticated_admission`: `NO_AUTHORIZED_ADMISSIONS`. The manifest schema now requires symbol-bound, lifecycle-bound, HMAC-approved independent decisions; the committed registry has no trusted authorities and no decisions.
- `quarantine_resolution`: `NO_AUTHORIZED_RESOLUTIONS`. Quarantine release likewise requires a trusted HMAC-approved independent decision bound to the exact quarantine key.

## Regeneration

```
python3 tools/export_scanner_reference_bundle.py --root . --stamp 2026-12-01
```

The export is deterministic: no wall-clock timestamp is emitted, records are sorted, and JSON is written with sorted keys.

## Tests

`test_p150_scanner_reference_export.py` covers security-master tier/flag mapping, corporate-action non-eligibility, unavailable adapter states, artifact hashes, deterministic regeneration, and fail-closed validation.
