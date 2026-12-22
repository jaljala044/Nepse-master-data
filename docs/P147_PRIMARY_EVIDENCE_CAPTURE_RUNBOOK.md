# P147 — Owner-Operated Primary Evidence Capture Runbook

**Purpose:** reproducible, auditable intake of owner-supplied official NEPSE
artifacts for the 77-symbol unverified lifecycle queue. Captures are evidence
metadata only — they never promote records; `admitted_records` stays 0 until a
human-signed `evidence/release_gate_approval.json` exists.

## 0. What this does NOT do

- Does not fetch from NEPSE itself (no live network capture is implemented or
  claimed — see `evidence/p147_source_blocker_report.md`).
- Does not modify source bytes, effective dates, or lifecycle statuses.
- Does not treat `listingDate`, `tradingStartDate`, `capitalGainBaseDate`, or
  any current-state classification snapshot as proof of a historical first
  executed trade.
- Synthetic fixtures are for pipeline testing only and can never be imported
  as `official` primary evidence (enforced by the validator).

## 1. Prerequisites

- Repo checkout of `jaljala044/Nepse-master-data`, branch
  `research/v301-master-admission` at `19486899` or later.
- Python 3.11+; no third-party packages required (stdlib only).
- Owner-supplied raw artifacts obtained through authorized channels
  (NEPSE website, NEPSE office, regulator circulars, licensed data feeds).

## 2. Artifact requirements per symbol

From `evidence/p147_capture_readiness_2026-12-01.json` each symbol lists
`missing_primary_artifacts`. Typical set:

| document_kind | Needed for | Notes |
|---|---|---|
| `security_classification` | all 77 | snapshot **at the trading-start era**, not current |
| `trading_commencement` | all 77 | circular/notice with effective date |
| `isin_allotment` / `listing_notice` | all 77 | binds ISIN + security id + symbol |
| `corporate_action` | 8 identity cases | continuity record bridging listing→trading start |
| `daily_bulletin` / `floorsheet` | 27 COVERAGE_GAP | pre-2012 NEPSE publications |
| `other` | sparse/re-listed (37) | re-listing/restructuring records |

For identity-boundary cases, continuity across an ISIN/security-id change
requires **historical** records on both sides of the change — a single
snapshot cannot prove it.

## 3. Producing a capture manifest

For each artifact the owner obtains, create one record per
`evidence/p147_capture_manifest_schema.json`. Required fields per capture:

- `capture_id` — unique, e.g. `nepse-cls-2010-NABIL`
- `source_authority` — `official` | `secondary` | `synthetic`
- `source_url_or_document_id` — real URL or stable circular id
- `retrieved_at` — UTC ISO-8601, not in the future
- `capture_environment` — where bytes were obtained (e.g. `owner-workstation`,
  `github-actions ubuntu-24.04`)
- `content_type`, `sha256` (lowercase hex of the **original bytes**),
  `byte_size`, `raw_path` (file preserved byte-identical next to manifest),
  `parser_version` (`none` if unparsed)
- Optional: `symbol`, `isin`, `security_id`, `effective_date`,
  `document_kind`, `parsed_path`, `notes`

Compute hashes, e.g.:

```bash
shasum -a 256 path/to/artifact.pdf
stat -f %z path/to/artifact.pdf   # macOS; use stat -c %s on Linux
```

## 4. Commands

```bash
# 1. Validate only (no writes)
python3 tools/p147_capture_intake.py validate --manifest my_manifest.json

# 2. Dry-run import (prints plan, writes nothing)
python3 tools/p147_capture_intake.py import --manifest my_manifest.json

# 3. Apply import (copies bytes to evidence/captures/<UTC-date>/,
#    writes import_index.json; refuses overwrite; admitted_records=0)
python3 tools/p147_capture_intake.py import --manifest my_manifest.json --apply

# 4. Regenerate per-symbol capture readiness
python3 tools/p147_capture_intake.py readiness
```

## 5. Validation guarantees (enforced, tested)

- Missing provenance fields, malformed/future timestamps, bad SHA-256,
  size mismatch, missing raw file, duplicate `capture_id`, unknown fields →
  rejection.
- `synthetic` records cannot claim official `document_kind`s.
- Conflicting ISIN/security-id values across snapshots are preserved as
  conflicts, never auto-resolved.
- Import is idempotent-safe: existing destinations are never overwritten.

## 6. Synthetic fixture

`evidence/p147_synthetic_fixture/` contains a clearly-marked synthetic
manifest + raw sample exercising the full validate→dry-run→import path.
It was imported once under `evidence/captures/2026-12-01/` with
`source_authority: synthetic` — it is **not** evidence and must never be
cited as such.

## 7. Credential handling

- Never commit credentials, session cookies, or licensed-feed tokens.
- If a source requires an account, the owner performs retrieval; the repo
  only ever sees the resulting artifact bytes + manifest metadata.
- `capture_environment` should identify the host class, not secrets.

## 8. Blocked sources

If NEPSE remains unreachable or historical artifacts cannot be obtained,
record the attempt in `evidence/p147_source_blocker_report.md` and continue
offline validation. Do not claim live capture without a successful import
index entry backed by real bytes.
