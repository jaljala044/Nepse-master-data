# NEPSE Master Data Contract (v1)

## Purpose and ownership

This repository is the canonical home for **reference/master data only**: listed instruments, issuer identity, security identifiers, sector classification, and effective-dated corporate/reference events. It is not an OHLCV or floorsheet archive. Raw market observations remain in the market-data repository; this repository must not duplicate them.

This contract defines structure only. No stock universe or issuer rows are seeded until each record has an attributable source and review evidence.

## Required entities

### Instrument

| Field | Type | Rule |
|---|---|---|
| instrument_id | string | Stable internal identifier; never derived solely from ticker |
| symbol | string | Required, uppercase normalized display ticker |
| issuer_id | string | Foreign key to Issuer |
| instrument_type | enum | equity, mutual_fund, debenture, preference_share, other |
| exchange | string | NEPSE |
| listing_date | date/null | Source-backed; null if unknown |
| delisting_date | date/null | Effective date; null while active/unknown |
| status | enum | active, suspended, delisted, pending, unknown |
| valid_from / valid_to | date | Effective-dated record interval |
| source_record_ids | array | References to source evidence records |

### Issuer

| Field | Type | Rule |
|---|---|---|
| issuer_id | string | Stable internal identifier |
| legal_name | string | Source-backed legal name |
| aliases | array | Preserve historical/alternate names |
| registration_id | string/null | Only when sourced |
| website | string/null | Source-backed URL |
| valid_from / valid_to | date | Effective-dated interval |
| source_record_ids | array | References to source evidence records |

### Sector classification

Use a controlled sector taxonomy with sector_id, sector_name, parent_sector_id, taxonomy_version, and effective dates. Store instrument-sector assignments separately with instrument_id, sector_id, valid_from, valid_to, source_record_ids, and review status. Never overwrite historical classifications.

### Source evidence record

Every accepted master-data attribute must link to an evidence record containing:
- evidence_id, entity_type, entity_id, field_name
- source_name, source_url_or_document_id, source_record_locator
- retrieved_at_utc, source_published_at (nullable), source_revision (nullable)
- raw_value, normalized_value, content_sha256
- authorization_status, evidence_tier, validation_status
- reviewed_by and reviewed_at_utc (nullable)

## Acceptance and conflict rules

1. Never invent symbols, company names, sectors, dates, identifiers, or corporate actions.
2. Keep raw source values and normalized values side by side.
3. A source disagreement creates a conflict record; do not silently select a winner.
4. Apply effective dates; ticker changes, mergers, name changes, suspensions, and delistings must not rewrite prior history.
5. Do not treat a hash match as source authorization or evidence of truth.
6. Only source-authorized, lineage-complete, reviewed records may be marked approved.
7. Unverified fields remain null/unknown and are excluded from claims requiring them.

## Proposed layout

- schema/: versioned JSON Schemas for issuer, instrument, sector, assignments, evidence, and conflicts.
- data/approved/: reviewed canonical snapshots.
- data/staging/: unapproved candidate imports (never consumed as canonical).
- evidence/manifests/: source manifests and hashes.
- tests/: schema, referential-integrity, effective-date, and conflict tests.

## Relationship to the integrated NEPSE AI project

- nepse-smc-data: validated market observations and validation package.
- nepse-history-starter: import/backfill tooling.
- nepse-automation: acquisition, recurring checks, and audit orchestration.
- nepse-elite-ai-scanner-pro: consumes approved master data and market datasets.
- This repository: canonical instrument/issuer/sector reference data only.

**Current status:** contract defined; data population, source authorization review, and production approval remain pending.
