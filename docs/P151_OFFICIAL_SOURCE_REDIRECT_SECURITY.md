# P151 — Official-Source Redirect Security

**Baseline:** P150 @ `901c430a` (branch now at `6631c49` after parallel P153–P181 work; p150 tool unchanged).
**Defect fixed:** P150 `fetch_url()` recorded redirects but let urllib
auto-follow them; `source_authority=official` was checked only against the
initial hostname, so an official→unapproved redirect could produce
official-classified evidence.

## Changes (`tools/p150_public_source_capture.py`)

### URL validation (`_validate_fetch_url`)
- `urllib.parse.urlparse` structural check: https-only scheme, hostname
  present and well-formed, **no userinfo/credentials**, port numeric and in
  range. Malformed URLs rejected before any request.

### Manual redirect loop (`fetch_url`)
- Redirects are no longer auto-followed: a `_RefuseRedirect` handler surfaces
  3xx as `HTTPError`; the loop validates each `Location` (resolved with
  `urljoin` for relative redirects), enforces https, re-validates structure,
and caps at 5 hops.
- `allowed_hosts` parameter: when set (official authority → `OFFICIAL_HOSTS`),
  **every hop hostname must match the allowlist exactly** — suffix spoofs
  (`evilnepalstock.com.np`, `nepalstock.com.np.evil.com`), HTTPS→HTTP
  downgrades, credential-bearing targets and unapproved destinations all
  raise `FetchError` → `cmd_fetch` exits 1 with **no fragment written**.
- Non-official (secondary) fetches still require https + structural validity
  but may cross hosts; the full hop chain is recorded either way.
- Provenance preserved: `redirects`, `hops` (per-hop url+status), `final_url`
  in every fragment.

### `assemble()` integrity
- Every fragment's `raw_path` must resolve inside its fragment root (no
  absolute/`..`/symlink escape), exist as a regular file, and match declared
  `byte_size` + `sha256` byte-for-byte before inclusion.
- Duplicate `capture_id` across fragments rejected; invalid IDs rejected;
  unreadable/malformed fragments rejected; problematic fragments remain
  ineligible. Manifest output still refuses overwrite.
- P147/P149 intake remains authoritative — assemble only produces a manifest;
  nothing bypasses `p147_capture_intake.py` validation.

## Tests

`test_p151_redirect_security.py` — **18 tests, all pass** (mocked opener):
malformed/credential/port/scheme URLs, official→unapproved redirect, HTTPS
downgrade, official→official redirect, relative redirect resolution,
suffix-spoof hosts, credential redirect targets, redirect-loop cap,
secondary cross-host allowance, end-to-end no-fragment-on-reject, plus
assemble: valid assembly, raw hash/size mismatch, traversal, symlink escape,
duplicate IDs, problem-fragment exclusion.

P150 suite (15) remains green — 33 capture-adapter tests total.

`admitted_records=0`; no lifecycle data touched.
