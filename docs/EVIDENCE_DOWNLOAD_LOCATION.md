# Owner evidence archive and download policy

## Owner-designated external archive and download location (2026-12-18)

For all NEPSE agents and operators on the owner's Mac, the single destination
for newly downloaded project evidence and other downloaded project files
(archives, raw source exports, PDFs, CSV/JSON, screenshots, reports and handoff
packages) is:

```bash
export NEPSE_EVIDENCE_DIR="/Volumes/Untitled 2/Evidence proof /Desktop/"
test -d "$NEPSE_EVIDENCE_DIR" && test -w "$NEPSE_EVIDENCE_DIR"
```

The directory component `Evidence proof ` ends with one literal space.
Always quote the path. The owner relocated the existing Desktop evidence
packages here and reported nine archive integrity checks passing on 2026-12-18.
Use this archive first; do not recollect, move or copy existing files just
because their old Desktop path is absent.

- Select this directory as the browser download destination (or use an explicit
  output directory in CLI downloads) **before** collecting project files.
  Do not use `~/Desktop`, `~/Downloads` or a repository as an archival destination.
- Verify the mounted directory exists and is writable before downloading. If not,
  stop that acquisition and request access to the designated directory; do not
  create a similarly named fallback or silently save project downloads elsewhere.
- Preserve raw bytes, publisher/source, retrieval timestamp, filename, size and
  SHA-256. Check existing hashes before collecting duplicates; never silently
  overwrite an original or conflicting version.
- External/hosted agents must not pretend the Mac volume is mounted. For approved
  transient CI/test staging, use only authorized private storage and existing
  manifest-bound inputs; the owner archive remains the final destination for new
  downloadable project artifacts. Do not publish private evidence, secrets or
  raw restricted payloads to GitHub. Keep runtime caches, source checkouts,
  dependencies and existing required test-staging layouts separate from archival
  downloads. Do not relocate canonical databases or rewrite pinned manifests.
- Archive integrity is not source certification or permission to admit records.
  Existing qualification, independent review and release gates remain unchanged.
  Production HOLD; AI/BUY disabled; canonical admissions zero unless separately
  authorized under the existing release policy.

## Operational download command

Use the shared helper from this repository's checkout (the URL must be an
authorized HTTPS source, and the filename must be a single basename):

```bash
bash tools/nepse-download.sh 'https://provider.example/authorized-export' 'export.csv'
```

The helper writes its temporary payload on the external archive, refuses a
missing destination, an existing filename, HTTP, unsafe filenames and failed
or empty transfers, then publishes with no-clobber move and prints SHA-256.
Check existing evidence by content/source before invoking it; matching filenames
are guarded automatically, different names are not automatically deduplicated.
Retain the retrieval time, publisher and source reference in the existing
provenance ledger. Do not include credentials in URLs or logs.

For browser downloads, choose the exact archive location in the Save dialog;
do not change unrelated personal browser downloads. The helper is not a global
browser setting.

Run `python3 tools/test_nepse_download.py` for isolated, synthetic transfer tests.
The tests do not access external network or the owner's actual volume.
