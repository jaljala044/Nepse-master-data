# P150 — Source-Reference and Provenance Integrity Hardening

**Status:** implemented, review-only (`admitted_records=0`)
**Branch:** `p150/evidence-integrity-hardening`
**Scope:** `tools/p147_capture_intake.py`, `evidence/p147_capture_manifest_schema.json`,
`test_p150_source_integrity.py`

P150 hardens the P147/P148 capture-intake manifest rules without repeating P149
archive work and without weakening any P147–P149 guarantee. All changes fail
closed: malformed or untrusted input is rejected at validation time, before any
bytes are staged.

## Rules enforced

| Rule | Implementation |
|---|---|
| Reject empty/malformed/untrusted source refs | `source_url_or_document_id` required non-empty string; `_source_ref_kind` classifies `url` vs `doc_id`; malformed values rejected. For `source_authority: official`, `_trusted_official_origin` requires the URL host or document issuer to be in the allowlist (`nepalstock.com`, `nepalstock.com.np`, `*.gov.np` incl. `sebon.gov.np`, `NEPSE`, `SEBON` issuers). Secondary authority may cite non-official origins. |
| Declared vs authenticated authority | New optional manifest field `authority_basis` ∈ `{declared_label, owner_attested, authenticated_endpoint, authenticated_document}` (default `declared_label`). `authenticated_*` requires `source_authority=official` **and** a trusted origin; otherwise rejected. Index records carry `provenance_status` ∈ `AUTHENTICATED_ENDPOINT`, `AUTHENTICATED_DOCUMENT`, `DECLARED_OFFICIAL_UNVERIFIED`, `SECONDARY_DECLARED`, `SYNTHETIC`, `UNKNOWN` — declared labels are never conflated with authenticated provenance. |
| Preserve complete manifest record | Index `manifest_record` now stores the full per-capture manifest dict verbatim (retrieval timestamps, source refs, security IDs, parser versions, environment/content metadata) alongside existing P149-compatible keys. |
| Real Gregorian dates + PIT | `effective_date` must parse as a real `datetime.date` (rejects `2026-02-30`, month 13, etc.) and must not be after `retrieved_at`'s date. `retrieved_at` must be timezone-aware and not in the future; `generated_at` likewise. |
| Security-ID schema | `security_id` accepts only positive integers ≤ 9,999,999,999 or digit strings of the same range (`"0007"` ok, leading-zero-only `"00"` rejected as zero, bools/floats/empty rejected). |
| Strict manifest schema | Top-level allows only `{manifest_version, generated_at, generated_by, captures}` (`additionalProperties` rejected); `generated_by` must be a non-empty string; per-capture unknown fields already rejected by P147 `ALLOWED_FIELDS` (now including `authority_basis`). `parsed_path` rejects absolute paths and `..` traversal. |
| Streaming SHA-256 + byte count | `validate_manifest` and `_copy_verify` now hash via `_hash_file` (1 MiB chunks) — no `read_bytes()` of evidence anywhere in the intake path. Both size and digest are verified against the manifest. |

## Regression coverage (`test_p150_source_integrity.py`, 24 tests)

- Empty/whitespace/null/non-string source refs; malformed refs (`notaurl`,
  `ftp://`, `javascript:`, `http://`); untrusted hosts incl. suffix-spoofed
  `nepalstock.com.evil.com`; untrusted document issuers.
- Authenticated basis on secondary authority rejected; authenticated basis on
  untrusted origin rejected; trusted origins accepted for both URL and doc-id
  forms; secondary sources exempt from the official allowlist.
- Impossible Gregorian dates, future `effective_date`, out-of-order
  retrieval; bool/zero/negative/float/malformed/oversized `security_id`.
- Unknown top-level fields, non-string `generated_by`, future `generated_at`,
  `parsed_path` traversal.
- 64 MiB artifact validates cleanly through the streaming path; single-byte
  tamper in a 5 MiB artifact is detected by SHA-256.
- Import index preserves `manifest_record` verbatim and emits
  `provenance_status`; declared-official imports index as
  `DECLARED_OFFICIAL_UNVERIFIED`.

## Invariants preserved

- `admitted_records=0` on every import; no lifecycle or canonical promotion.
- P147/P148 transactional import, no-clobber publish, rollback on copy/hash
  failure (P148 test seam `shutil.copyfile` retained — post-copy verification
  now hashes the staged file in chunks).
- P149 archive-integrity checks untouched (index `stored_path` containment,
  prior-capture scan) — `scan_capture_archive` remains fail-closed.
- No raw evidence modified; fixtures are synthetic temp-dir artifacts.

## Verification

```
python3 -m unittest test_p150_source_integrity   # 24 tests
python3 -m unittest discover                      # full suite
```
