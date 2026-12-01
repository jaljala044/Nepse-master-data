# P148 — Capture Intake Security Review

**Scope:** hardening of `tools/p147_capture_intake.py` before any credentialed
evidence capture. Baseline: P147 @ `72a1633892ade06eac84c92fbfe4adc7e37be7f8`.

## 1. Path & filename security

| Control | Implementation |
|---|---|
| `raw_path` confinement | resolved with `Path.resolve(strict=True)`; must stay inside the manifest's own directory; absolute paths, `~`, and any `..` part rejected |
| Symlink escapes | resolved-path parent check rejects links pointing outside the manifest dir |
| File types | allowlist: `.json .csv .pdf .bin .txt .xml .html .htm .png .jpg .jpeg .xlsx .zip` |
| `capture_id` | `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` — no separators, no leading dot, max 64 |
| Destination | `evidence/captures/<UTC-date>/batch-<uuid12>/<sanitized-name>`; filename rebuilt from validated `capture_id` + sanitized basename; all destinations proven inside `CAPTURES_ROOT` |
| Global duplicate IDs | `validate_manifest` scans **all** `evidence/captures/**/import_index*.json` (including legacy `import_index.json`), not just the current manifest; re-checked under the import lock |

## 2. Transactional import

1. Full manifest validation (preflight) before any byte is written.
2. `fcntl.flock` on `evidence/captures/.import.lock` serializes concurrent imports; lock contention fails closed.
3. Unique batch dir `batch-<uuid>` created with `exist_ok=False`.
4. Each artifact copied to `.tmp-*` staging name, then **post-copy** size +
   SHA-256 verified against the manifest before publish.
5. Publish via `os.link` (atomic hardlink) — fails `FileExistsError` on any
   collision; falls back to `os.rename` only when destination provably absent.
6. Index `import_index-<batch>.json` written last via temp+link; unique name
   per batch — no index is ever overwritten.
7. Any failure → all published/staged/tmp files of this batch removed,
   batch dir removed if empty, diagnostic printed, rc=1. No partial batch
   can remain (verified by tests).

## 3. Provenance & schema hardening

- `source_url_or_document_id` must be `https?://…` or a strict document-id
  pattern; `retrieved_at`/`generated_at` must be timezone-aware ISO-8601 and
  not in the future.
- `symbol` `^[A-Z0-9]{2,20}$`; `isin` corrected to `^NPE[0-9A-Z]{9}$`
  (real NEPSE ISINs are 12 chars — P147 schema had `{8}`, fixed in both the
  validator and `p147_capture_manifest_schema.json`); `security_id` positive
  int or digit string.
- `synthetic`/`secondary` sources cannot claim any official `document_kind`
  (all kinds except `other`).
- `admitted_records` nonzero at manifest or capture level → rejected.
- Conflicting ISIN/security-id values across captures are accepted and
  preserved — the intake layer never resolves identity conflicts.
- Capture metadata has no fields that can touch lifecycle dates or admission;
  unknown fields rejected.
- Intake writes only under `evidence/captures/`; it cannot modify the sweep,
  classification, cohort, or gate files.

## 4. Adversarial coverage

`test_p148_capture_intake_security.py` — 21 tests; manifest:
`evidence/p148_adversarial_test_manifest.json`. Cases: traversal, absolute
path, symlink escape, file-type allowlist, malicious IDs, cross-manifest and
re-import duplicates, flock concurrency, tampered bytes, mid-batch rollback,
post-copy corruption, synthetic/secondary-as-primary, timestamp manipulation,
admission bypass, ISIN conflict preservation, date-semantics distinction.

## 5. Known limitations (explicit)

- Hardlink publish requires same-filesystem staging (always true: staging is
  inside `CAPTURES_ROOT`).
- `os.rename` fallback could overwrite on exotic filesystems if a
  destination appears between check and rename — mitigated by flock for
  in-repo writers; external writers are out of scope.
- Orphaned capture files without an index are possible only on host crash
  between publish and index write; audit = scan batch dirs vs indexes.
- Live NEPSE reachability unchanged — see `evidence/p147_source_blocker_report.md`.

`admitted_records=0` throughout; no lifecycle record touched.
