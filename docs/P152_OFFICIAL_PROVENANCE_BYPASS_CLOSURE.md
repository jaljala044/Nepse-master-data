# P152 — Official-Evidence Provenance Bypass Closure

Date: 2026-12-01 · Branch: `research/v301-master-admission` · `admitted_records=0`

## Defect

P150/P151 enforced the official-host allowlist **at fetch time** and
**at assemble time**, but the P147 intake validator accepted any well-formed
`source_url_or_document_id` for `source_authority=official` — including
document-identifier strings, third-party URLs, http:// downgrades,
userinfo-bearing URLs and suffix-spoofed hosts. A hand-edited fragment or
manifest could therefore claim official authority without approved-source
provenance.

## Fix — two independent layers

### Layer 1: `tools/p147_capture_intake.py` (intake authority)

`validate_manifest()` now requires every `source_authority=official`
capture to satisfy `_official_source_url()`:

- `source_url_or_document_id` must parse as a URL with `https` scheme
- hostname must **exactly** equal a member of `OFFICIAL_HOSTS`
  (`nepalstock.com.np`, `www.nepalstock.com.np`,
  `newweb.nepalstock.com`, `nepse.com.np`, `www.nepse.com.np`,
  `cdsc.com.np`, `www.cdsc.com.np`) — suffix spoofs such as
  `nepalstock.com.np.evil.com` fail the exact match
- no userinfo (`user:pw@host` rejected)
- port absent or in `1..65535` (`urlparse` `.port` `ValueError` rejected)
- trailing-dot hostnames rejected (no canonicalization leniency)
- document-identifier strings (`NEPSE-NOTICE-…`) cannot carry official
  authority — they remain valid for `secondary`/`synthetic` only when the
  document kind permits

`OFFICIAL_HOSTS` is duplicated in the intake module (kept in sync with
`tools/p150_public_source_capture.py`) so the intake stays authoritative
even if the fetch tool is bypassed entirely.

### Layer 2: `tools/p150_public_source_capture.py` `assemble()`

Already enforced at P152 start; verified and retained:

- official fragments must carry `request_url` **and** `final_url`
- every provenance URL — `request_url`, `final_url`, each `hops[].url`,
  each `redirects[]` entry — must pass `_validate_fetch_url` (https-only,
  no userinfo, valid port) **and** have hostname in `OFFICIAL_HOSTS`
- raw bytes re-verified: `raw_path` confined to fragment root (no
  absolute/traversal/symlink escape), `byte_size` and SHA-256 must match
  actual bytes, duplicate `capture_id` across fragments rejected,
  fragments with `validation_problems` excluded, manifest no-overwrite

Redirect metadata in a fragment is treated as **attacker-controlled
input**: assemble re-validates every hop rather than trusting it, and a
forged "all-official" chain still cannot smuggle a non-allowlisted hop.

## Residual limitation (documented, not hidden)

Both layers validate *URL provenance*, not *byte authenticity*: a fully
hand-forged fragment declaring `request_url=https://nepalstock.com.np/…`
with self-consistent hashes would pass assemble and intake. Closing that
requires a fetch-time signature/HMAC or a trusted capture host — flagged
as future work. What P152 guarantees: no fragment can claim official
authority with third-party, malformed, downgraded, credential-bearing,
port-invalid, suffix-spoofed, or missing provenance, and synthetic/
secondary material cannot be promoted by editing `source_authority` or
`document_kind`.

## Tests — `test_p152_provenance_bypass.py` (18 tests, all pass)

Intake layer: valid official URL accepted; third-party, suffix-spoof,
http downgrade, userinfo, invalid port, document-id-as-official,
secondary/official-kind promotion, authority-flip attacks all rejected.

Assemble layer: forged official fragment, modified `final_url`,
missing `final_url`, unapproved hop in `hops[]`, unapproved entry in
`redirects[]`, raw hash mismatch — all rejected; valid official fragment
assembles to a `p147.v1` manifest whose capture passes intake validation;
secondary fragments unaffected.

## Verification

- Focused: `test_p152_provenance_bypass` 18/18; P147+P148+P149 intake
  suites 64/64; P150+P151 suites 33/33 — **115 focused tests OK**
- `py_compile` clean on both modified tools
- Full `unittest discover` and exact-head CI recorded in the P152
  completion report / progress register.

## Invariants preserved

`admitted_records=0`; no lifecycle date/status changes; no promotions;
P147/P148/P149 fail-closed, no-clobber and rollback guarantees untouched;
no credentials committed; no self-merge.
