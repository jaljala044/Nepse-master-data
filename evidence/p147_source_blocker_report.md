# P147 — Source Blocker Report

**Date:** 2026-12-01 · **Scope:** primary lifecycle evidence for 77 unverified symbols

## Verified unreachable / unavailable

| Source | Status | Evidence |
|---|---|---|
| `nepalstock.com.np` NEPSE API (classification, company list, security history) | Unreachable from build environment — `curl` exit 000 (network/geo block) | attempted 2026-12-01 |
| Historical (pre-2012) NEPSE security-classification snapshots | No known endpoint; captured API surface is current-state only | P146 manifest `unavailable_primary_sources` |
| NEPSE first-executed-trade ledger | Not published in captured API surface | same |
| ISIN / security-id change history | No endpoint in captured API surface | same |
| Contemporaneous trading-commencement circulars (pre-2012) | Not in repo evidence; requires NEPSE office/publication archive | P146 request queue |

## Owner-actionable paths (no self-service route exists)

1. **Credentialed/authorized host capture** — run
   `backend/capture_nepse_security_classification.py` (scanner repo) or an
   equivalent paginated fetch from a host that can reach `nepalstock.com.np`,
   then import results via `tools/p147_capture_intake.py`.
2. **NEPSE publications archive** — listing notices, trading-commencement
   circulars and daily bulletins for 2007–2014 starts (27 COVERAGE_GAP
   symbols) must come from NEPSE/registry archives or licensed feeds.
3. **Corporate-action records** — required for the 8 identity-boundary cases
   (CZBIL, GBIME, JBBL, KBL, MNBBL, PCBL, SADBL, SANIMA) to prove entity
   continuity; single current snapshots cannot establish ISIN continuity.

## What was completed offline (no access needed)

- P146 77-symbol matrix re-audited: hashes verified, 62/15 split disjoint.
- Capture manifest schema + validation CLI implemented and tested (18 tests).
- Synthetic end-to-end import exercised (`evidence/captures/2026-12-01/`).
- Per-symbol readiness report generated for all 77 symbols.

## Explicit non-claims

- No live NEPSE capture was performed or is claimed.
- The synthetic fixture under `evidence/captures/` is test data only.
- `admitted_records=0`; no lifecycle record promoted or dated.

## P148 update (2026-12-01)

Capture intake hardened (`tools/p147_capture_intake.py`): path confinement,
symlink/traversal rejection, global duplicate-ID detection across all import
indexes, flock-serialized transactional batch import with post-copy SHA-256
verification and rollback, synthetic/secondary promotion blocks, corrected
ISIN pattern (NPE + 9 chars). 21 adversarial tests in
`test_p148_capture_intake_security.py`; see
`docs/P148_CAPTURE_INTAKE_SECURITY_REVIEW.md` and
`evidence/p148_adversarial_test_manifest.json`.

Source availability unchanged: NEPSE API still unreachable; owner/credentialed
capture remains the only path to primary evidence.

## P149 update (2026-12-01)

Intake further hardened: fail-closed archive scan (any damaged index blocks
imports), os.link-only no-clobber publish (rename fallback removed),
failed-batch preservation with diagnostics, read-only archive audit tool
(`tools/p149_capture_archive_audit.py`, real archive CLEAN), manifest bytes +
full provenance embedded per batch, readiness now reflects actual imports.
15 archive-integrity tests + 10 defect-review tests added; 64 intake tests
total green. Source availability unchanged — credentialed capture still
required.

## P150 update (2026-12-01)

Public capture adapter implemented (`tools/p150_public_source_capture.py`,
15 tests). Live probes confirm network-level unreachability, not source
absence: nepalstock.com.np TLS/HTTP stall, nepse.com.np DNS failure,
cdsc.com.np connect timeout. Per-source diagnostics + reproduction commands
in `evidence/p150_public_source_capture_results_2026-12-01.json`. Acquisition
requires an unrestricted host or GitHub Actions runner; the public API needs
no credentials. `admitted_records=0`.
