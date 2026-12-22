# P149 — Import Archive Integrity & No-Clobber Guarantee

**Baseline:** P148 @ `e939eab80c1c7ef12c02b2f39353b079799db766`.
**Scope:** `tools/p147_capture_intake.py` (hardened further), new
`tools/p149_capture_archive_audit.py`, `test_p149_archive_integrity.py` (15 tests).

## 1. Fail-closed index integrity

`scan_capture_archive()` (replaces silent `_iter_prior_capture_ids`) now runs
on **every** import validation and rejects the import if ANY index under
`evidence/captures/` is:

- unreadable (OSError) or malformed JSON
- missing `admitted_records`/`artifact`/`captures` fields, or `admitted_records != 0`
- containing entries missing `capture_id`/`stored_path`/`sha256`/`byte_size`
- referencing a `capture_id` already used anywhere in the archive
- referencing a `stored_path` that escapes the archive, is missing, has wrong
  size, or fails SHA-256 re-verification
- sharing one artifact path across multiple indexes

Nothing is silently skipped; a damaged archive blocks all new imports until
an operator repairs it. See §4 for the recovery procedure.

## 2. Atomic no-clobber publication

- `os.rename` fallback **removed**. Publication is `os.link` only — atomic,
  fails `FileExistsError` on collision, fails `OSError` on filesystems
  without hardlink support (import rejected, never silently degraded).
- Destinations are pre-verified inside `evidence/captures/<date>/batch-<uuid>/`
  with sanitized names; external-writer collisions fail closed because the
  link itself is the guard.
- On any mid-import failure the batch is **preserved**, not destroyed:
  `batch-<id>` is renamed to `failed-<id>` with `failure_diagnostic.json`
  (error, timestamp, manifest ref, published count). Original source bytes
  are never touched; staged copies are retained for audit.

## 3. Crash recovery & read-only audit

`tools/p149_capture_archive_audit.py [--root PATH] [--out FILE]` emits a
deterministic JSON report (schema: `evidence/p149_archive_audit_schema.json`)
covering:

- every `import_index*.json`: parseability, required fields, per-entry field
  presence, capture_id uniqueness across the whole archive, stored_path
  confinement, artifact existence, size and SHA-256 re-verification,
  cross-index duplicate references
- every `batch-*` dir: must contain ≥1 index; every artifact must be
  index-referenced; `.tmp-*` residue flagged
- `failed-*` dirs: reported with diagnostic presence (preserved evidence)
- stray artifacts not referenced by any index → warnings

The audit is strictly read-only (verified by test). Real archive audits
**CLEAN** (0 errors, 0 warnings).

## 4. Operator recovery procedure (manual, never automatic)

1. Run `python3 tools/p149_capture_archive_audit.py` — identify the damaged
   index/batch from `errors[]`.
2. **Do not delete anything.** Copy the damaged index aside
   (`cp` to a `.corrupt-<ts>` name outside `captures/` or a quarantine dir).
3. If the index is malformed JSON: restore from the batch's
   `failure_diagnostic.json`/source manifest, or regenerate the index entry
   list from the batch artifacts and re-verify each SHA-256 by hand.
4. If an artifact is missing/corrupt: re-import from the owner's original
   source bytes via a new manifest (new capture_ids); the old index entry
   stays as historical record.
5. Re-run the audit until `status: CLEAN`, then resume imports.

## 5. Test coverage (15 tests, `test_p149_archive_integrity.py`)

Malformed JSON index, unreadable index (chmod 000), missing index fields,
duplicate IDs across historical indexes, index→missing artifact, artifact
hash mismatch, destination collision (pre-created dest untouched),
`os.rename` fallback removal (source inspection), failed-batch preservation
with diagnostic, orphaned batch detection, clean-archive audit, corrupt-index
audit, read-only audit, recovery-without-deletion. P147 (18) + P148 (21)
suites remain green — 54 intake tests total.

`admitted_records=0` throughout; no lifecycle data touched.

## 6. Parallel defect-review fixes (test_p149_capture_intake_defects.py)

A defect-review suite (10 tests, all passing) drove additional hardening:

- `raw_path` must resolve to a **regular file** (directories rejected).
- `security_id` must be canonical positive digits (rejects 0, leading zeros,
  bools, >10 digits).
- `effective_date` must be a real calendar date (`2026-02-30` rejected).
- Required provenance strings (`source_url_or_document_id`,
  `capture_environment`, `content_type`, `parser_version`) must be non-empty.
- Manifest `generated_at` cannot be in the future.
- Archive-scan error messages prefixed `import index` for unambiguous audit.
- `parsed_path` confined to the manifest directory (no traversal/absolute).
- Import indexes now embed `manifest_sha256`, `manifest_byte_size` and
  `manifest_stored_path`; the exact manifest bytes are preserved inside the
  batch (`manifest-<batch>.json`), and every index entry carries full
  provenance fields.
- `readiness` now scans actual import indexes: per-symbol
  `capture_readiness` ∈ {OFFICIAL_CAPTURE_PRESENT_REVIEW,
  SECONDARY_OR_SYNTHETIC_CAPTURE_ONLY_REVIEW, NO_MATCHING_IMPORT} with
  `matched_imported_captures` (symbol/ISIN/security-id matching) and an
  `import_scan` summary including archive errors.
- Audit tool excludes `manifest-*` provenance files from artifact checks.
