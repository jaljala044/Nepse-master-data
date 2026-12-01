# P152 — Source-Reference and Provenance Integrity Hardening (intake)

**Status:** implemented, review-only (`admitted_records=0`)
**Scope:** `tools/p147_capture_intake.py`, `evidence/p147_capture_manifest_schema.json`,
`test_p152_source_integrity.py`

This change (P152) hardens the P147–P149 capture-intake manifest rules. It is
complementary to — and does not repeat — the parallel P150 public-source
capture adapter (`tools/p150_public_source_capture.py`); the intake now
shares that adapter's `OFFICIAL_HOSTS` allowlist so fetch and intake cannot
drift apart. All rules fail closed: malformed or untrusted input is rejected
at validation time, before any bytes are staged.

## Rules enforced

| Rule | Implementation |
|---|---|
| Reject empty/malformed/untrusted source refs | `source_url_or_document_id` must be a non-empty string matching the URL or document-id grammar; `_source_ref_kind` classifies `url` vs `doc_id`. For `source_authority: official`, `_trusted_official_origin` requires an exact host match against the P150 adapter `OFFICIAL_HOSTS` (nepalstock.com.np, newweb.nepalstock.com, nepse.com.np, cdsc.com.np + www variants) for URLs, or a `NEPSE`/`SEBON`/`CDSC` issuer prefix for document ids. Secondary/synthetic sources are exempt. If the adapter module cannot be loaded the allowlist is empty — every official URL claim becomes untrusted (fail-closed). |
| Declared vs authenticated authority | New optional manifest field `authority_basis` ∈ `{declared_label, owner_attested, authenticated_endpoint, authenticated_document}` (default `declared_label`). `authenticated_*` requires `source_authority=official` **and** a trusted origin; otherwise rejected. Import index records carry a derived `provenance_status` ∈ `AUTHENTICATED_ENDPOINT`, `AUTHENTICATED_DOCUMENT`, `DECLARED_OFFICIAL_UNVERIFIED`, `SECONDARY_DECLARED`, `SYNTHETIC`, `UNKNOWN` — declared labels are never conflated with authenticated provenance. |
| Preserve complete manifest record | P149 already embeds the full capture dict (`**cap`) in every index record; P152 adds explicit `authority_basis` + `provenance_status` fields alongside `stored_path`, hashes and `admitted_records=0`. |
| Real Gregorian dates + PIT | Upstream P149 `_valid_date` already rejects impossible dates; P152 adds the point-in-time rule: a valid `effective_date` must not be after `retrieved_at`'s date. `retrieved_at`/`generated_at` must be timezone-aware and not in the future. |
| Security-ID schema | Upstream P149 canonical check retained: positive integer ≤ 9,999,999,999 as int (never bool) or canonical digit string (no leading zeros, `"7"` ok, `"007"`/`"00"`/floats/bools rejected). |
| Strict manifest schema | Top-level allows only `{manifest_version, generated_at, generated_by, captures, admitted_records}`; unknown top-level fields rejected; `generated_by` must be a non-empty string; per-capture unknown fields rejected via `ALLOWED_FIELDS` (now including `authority_basis`). `parsed_path` keeps the P149 traversal + base-dir confinement checks. |
| Streaming SHA-256 + byte count | `_hash_file` (1 MiB chunks) replaces `read_bytes()` hashing in both `validate_manifest` and post-copy `_copy_verify` — no whole-file buffering anywhere in the intake path. |

## Regression coverage (`test_p152_source_integrity.py`, 24 tests)

- Empty/whitespace/null/non-string source refs; malformed refs (`notaurl`,
  `ftp://`, `javascript:`, `http://`); untrusted hosts incl. suffix-spoofed
  `nepalstock.com.evil.com`; untrusted document issuers.
- Authenticated basis on secondary authority rejected; authenticated basis on
  untrusted origin rejected; trusted adapter hosts and NEPSE/SEBON/CDSC doc
  ids accepted; secondary sources exempt from the official allowlist.
- Impossible Gregorian dates, future `effective_date` (PIT), out-of-order
  retrieval; bool/zero/negative/float/malformed/oversized/non-canonical
  `security_id`.
- Unknown top-level fields, non-string `generated_by`, future `generated_at`,
  `parsed_path` traversal (upstream P149 checks).
- 64 MiB artifact validates cleanly through the streaming path; single-byte
  tamper in a 5 MiB artifact is detected by SHA-256.
- Import index preserves the complete capture record verbatim (P149 `**cap`
  embedding) and emits `provenance_status`; declared-official imports index as
  `DECLARED_OFFICIAL_UNVERIFIED`.

## Invariants preserved

- `admitted_records=0` on every import; no lifecycle or canonical promotion.
- P147/P148 transactional import, no-clobber publish, rollback on copy/hash
  failure (P148 `shutil.copyfile` test seam retained — post-copy verification
  hashes the staged file in chunks).
- P149 archive integrity untouched: fail-closed `scan_capture_archive`,
  index `stored_path` confinement, duplicate capture-id detection across
  manifest and prior imports.
- No raw evidence modified; fixtures are synthetic temp-dir artifacts.

## Verification

```
python3 -m unittest test_p152_source_integrity   # 24 tests
python3 -m unittest discover                      # full suite
```
