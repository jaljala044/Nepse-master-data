# P154 — Fetch-Time Evidence Authenticity (Capture Attestation)

Date: 2026-12-01 · Branch: `research/v301-master-admission` · `admitted_records=0`

## Gap closed

P152 guaranteed that an `official` claim must carry approved official-source
**URLs** — but a fully hand-forged P150 fragment with self-consistent SHA-256,
byte size, URLs, timestamps and redirect metadata could still pass `assemble()`
and intake, because nothing bound the fragment to an actual fetch event
performed by the capture tool.

## Mechanism

`tools/p154_capture_attestation.py` issues a **detached HMAC-SHA256
attestation** for each fetch fragment:

```
<fragment>.attest.json = {
  "attestation_version": "p154.v1",
  "payload": { capture_id, tool, tool_version, source_authority,
               request_url, redirects, hops, final_url, http_status,
               retrieved_at, sha256, byte_size, content_type,
               document_kind, symbol, security_id, isin, effective_date,
               capture_environment, fragment_sha256 },
  "signature": "hmac-sha256:<hex>"
}
```

- The signature covers **canonical JSON of every capture field plus
  `fragment_sha256`** — the SHA-256 of the entire fragment file. Any byte-level
  edit (fields, hashes, URLs, timestamps, redirect chains, metadata) changes
  either a bound field or `fragment_sha256` and is detected on verify, even if
  the attacker recomputes the fragment's own `sha256`/`byte_size`.
- `verify` compares the signature in constant time (`hmac.compare_digest`),
  then **rebuilds the payload from the current fragment** and diffs every
  field — catching both fragment tampering and attest-file tampering.

## Trusted signing boundary & key custody

- Key material comes from `--key-file` (must resolve **outside** the repo —
  in-repo key files are refused) or env `NEPSE_CAPTURE_KEY` (≥16 bytes or
  64-hex). The key is **never** written to the repo, evidence, manifests,
  fragments or logs.
- Whoever holds the key can sign — that is the genuine trust boundary.
  Operationally the key must live on the capture operator's machine (or
  later an HSM/KMS); it must never be committed, shared with fragment
  authors, or stored beside captures. Rotating the key invalidates all
  prior attestations — rotate deliberately and re-attest.
- Verification boundary: `assemble --attest-key-file K` (or env key)
  verifies every sibling `.attest.json`. A **present but invalid or
  unverifiable** attestation **rejects the whole assemble** (fail-closed).
  An **absent** attestation is allowed but the capture is emitted with
  `attestation_status=DECLARED_UNATTESTED` — pre-P154 captures (e.g. Agent-4's
  genuine NEPSE/CDSC imports) remain compatible without being upgraded.
- `attestation_status=VERIFIED` + `attestation_sha256` are recorded in the
  p147 manifest. Intake (`p147_capture_intake.py`) accepts these fields as
  **informational provenance only** — it cannot verify HMACs, so VERIFIED
  never upgrades authority by itself; enum/hex format is validated and the
  label is preserved verbatim for reviewer audit.

## Append-only register alternative (evaluated, not implemented)

An independently controlled append-only capture register (e.g. a signed
log shipped off-box per capture) was considered. Rejected for now because
it requires an always-online trusted writer; the HMAC scheme gives the same
non-repudiation property for the batch-assembly workflow at lower
operational cost. Revisit if captures move to unattended CI fetch.

## Tamper coverage (`test_p154_capture_attestation.py`, 20 tests)

- Round-trip attest→verify; env-key and key-file modes; missing/short/
  in-repo keys refused.
- Fragment edits detected: URL, timestamp, redirect chain, capture_id,
  symbol/metadata, http_status/content_type — **including after the
  attacker recomputes self-consistent hashes**.
- Attest-file payload and signature tampering detected; wrong key fails.
- Assemble integration: valid attest → `VERIFIED`; tampered attest →
  assemble rejects, no manifest written; attest-without-key → rejects;
  no attest → `DECLARED_UNATTESTED` (Agent-4 compatibility proven).
- Intake accepts the new fields, rejects bogus `attestation_status`.

## Threat model & residual risks

| Threat | Status |
|---|---|
| Hand-edited fragment claiming official URLs | Blocked at P152 (URL allowlist) |
| Self-consistent forged fragment + recomputed hashes | Blocked when attestation present — signature binds whole fragment |
| Forge attest without key | Blocked — HMAC-SHA256, constant-time compare |
| Steal key from repo | Blocked — in-repo key files refused; key never committed |
| Key compromise / malicious signer | **Residual** — whoever holds the key can mint attestations; custody is procedural (operator machine), not hardware-rooted |
| Attacker strips `.attest.json` before assemble | Downgrades to `DECLARED_UNATTESTED`, never upgrades — fail-safe |
| Raw artifact bytes swapped after fetch | Caught by assemble sha256/byte_size re-verify + intake post-copy verify (unchanged P149 guarantees) |
| Replay of a genuine attest onto a different fragment | Blocked — `fragment_sha256` + all bound fields must match |

**Honest boundary:** this proves a fragment was attested by the key holder
after fetch — it does not prove the bytes came from the claimed URL (that
was established at fetch time over TLS by the tool). A compromised capture
host or stolen key defeats it; that is documented, not hidden.

## Verification

- Focused: `test_p154_capture_attestation` 20/20
- `py_compile` clean; full discovery + exact-head CI in completion report.

## Invariants

`admitted_records=0`; no lifecycle changes; no promotions; no fabricated
captures or signatures; Agent-4 captures unaffected; no self-merge.
