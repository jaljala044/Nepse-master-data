# Owner evidence archive and download policy

## Owner-designated external archive and download location (2026-12-18)

For all NEPSE agents and operators on the owner's Mac, the single destination
for newly downloaded project evidence and other downloaded project files
(archives, raw source exports, PDFs, CSV/JSON, screenshots, reports and handoff
packages) is:

```bash
export NEPSE_EVIDENCE_DIR="/Volumes/Untitled 2/Evidence proof /Desktop/"
python3 - <<'PY'
import os
from pathlib import Path
v = Path("/Volumes/Untitled 2")
p = Path(os.environ["NEPSE_EVIDENCE_DIR"])
assert os.path.ismount(v) and v.resolve(strict=True) == v
assert p.resolve(strict=True) == p and p.is_dir() and os.access(p, os.W_OK)
assert p.stat().st_dev == v.stat().st_dev
PY
```

The directory component `Evidence proof ` ends with one literal space.
Always quote the path. Before using the shared helper on macOS, set the
owner-approved volume UUID from the mounted external archive:

```bash
diskutil info -plist "/Volumes/Untitled 2" | plutil -extract VolumeUUID raw -
export NEPSE_EVIDENCE_VOLUME_UUID="PASTE_THE_VERIFIED_VOLUME_UUID"
```

The helper refuses to download on macOS if this variable is unset or the
mounted volume's UUID differs. Do not copy a UUID from another device or infer
it from the volume name. The owner relocated the existing Desktop evidence
packages here and reported nine archive integrity checks passing on 2026-12-18.
Use this archive first; do not recollect, move or copy existing files just
because their old Desktop path is absent.

- Select this directory as the browser download destination (or use an explicit
  output directory in CLI downloads) **before** collecting project files.
  Do not use `~/Desktop`, `~/Downloads` or a repository as an archival destination.
- Preserve raw bytes, publisher/source, retrieval timestamp, filename, size and
  SHA-256. Check existing hashes before collecting duplicates; never silently
  overwrite an original or conflicting version.
- Mac operators: before each browser or CLI acquisition, verify the designated
  volume is actually mounted (not merely a writable directory), and verify
  the archive is on that volume. The shared helper enforces this for HTTPS
  downloads. If unavailable, stop that Mac acquisition; no fallback.
- Hosted jobs: new ad-hoc evidence acquisition must wait for an approved
  owner-archive handoff; a hosted runner must not claim the Mac volume is
  mounted. Existing manifest-bound CI/test staging remains permitted.
  Existing separately authorized public-source automated capture workflows
  may continue their established, rights-approved public evidence publication
  paths; this is not permission to publish private/restricted raw evidence,
  expand collection, or create a new archival destination. For example,
  `capture-nepse-daily-security-prices.yml` retains its existing public
  capture contract only where redistribution rights have already been
  established. Otherwise stop the acquisition/publication. Do not change
  independently owned capture workflows under this documentation change.
- Keep runtime caches, source repositories, dependencies and existing test staging
  separate from archival downloads; do not relocate canonical databases or rewrite pinned manifests.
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
or empty transfers, then uses the OS's exclusive exact-path rename (macOS RENAME_EXCL;
Linux RENAME_NOREPLACE for supported test environments), rejects file/directory/
symlink collisions, and verifies the published SHA-256 before reporting success.
Python 3 and curl are required. The command fails closed if exclusive publication
is not available.
Check existing evidence by content/source before invoking it; matching filenames
are guarded automatically, different names are not automatically deduplicated.
Retain the retrieval time, publisher and source reference in the existing
provenance ledger. Do not include credentials in URLs or logs.

For browser downloads, choose the exact archive location in the Save dialog;
do not change unrelated personal browser downloads. The helper is not a global
browser setting.

Run `python3 tools/test_nepse_download.py` for isolated, synthetic transfer tests.
The tests do not access external network or the owner's actual volume.
