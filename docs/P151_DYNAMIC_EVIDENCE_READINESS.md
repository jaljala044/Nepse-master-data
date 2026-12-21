# P151 — Dynamic Evidence Readiness

**Status:** implemented, review-only (`admitted_records=0`)
**Branch:** `p151/dynamic-evidence-readiness`
**Tool:** `tools/p151_dynamic_evidence_readiness.py`
**Evidence:** `evidence/p151_dynamic_readiness_2026-12-01.{json,csv}`

P151 computes per-symbol evidence readiness **at run time** — it is never a
frozen snapshot. Each `run` re-scans the live capture archive and re-reads the
latest recorded source-probe evidence, then emits a dated JSON + CSV report.

## Inputs (all committed, hash-pinned upstream)

| Input | Role |
|---|---|
| `p146_primary_evidence_matrix_2026-12-01.json` | 77 symbols: cohort, P146 status, required primary artifacts, ISIN/security-id |
| live `evidence/captures/` archive | import records via P147 `_iter_import_records` + P149 fail-closed `scan_capture_archive` |
| `p150_public_source_capture_results_2026-12-01.json` | per-source probe availability (reachable / failure_category / credentials) |

## Readiness states (fail-closed)

- `OFFICIAL_EVIDENCE_PRESENT_REVIEW` — ≥1 `source_authority=official` capture matched by symbol/ISIN/security-id
- `NON_OFFICIAL_EVIDENCE_ONLY` — only secondary/synthetic captures matched
- `NO_EVIDENCE_CAPTURED` — nothing matched; `acquisition_state` is
  `AWAITING_CAPTURE` (some probed source reachable),
  `ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE` (all probes failed), or
  `ACQUISITION_STATUS_UNKNOWN_NO_PROBE` (no probe evidence — never assumed)
- `READINESS_UNKNOWN_ARCHIVE_ERRORS` — archive scan found integrity errors;
  **no readiness claim is possible for any symbol**

Matching reuses the P147 rule: symbol equality OR ISIN equality OR normalized
security-id equality; bool security-ids can never match (`_norm_sid`).

## Current result (2026-12-01)

- Archive: `CLEAN` (1 synthetic fixture import scanned, 0 integrity errors)
- Probe evidence: present; **all 4 probed official sources unreachable**
  (nepalstock TLS stall, nepse.com.np DNS failure, cdsc/connect timeouts)
- All **77** symbols: `NO_EVIDENCE_CAPTURED` +
  `ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE`

This is the honest state: readiness cannot advance until captures arrive via
an unrestricted host / GitHub Actions runner (P150 adapter) or credentialed
capture (P147 runbook). `admitted_records=0` throughout.

## Tests

`test_p151_dynamic_readiness.py` — 14 tests: source-availability parsing,
official vs non-official distinction, blocked/awaiting/unknown acquisition
states, archive-error fail-closed, security-id/ISIN/bool matching, sort order,
malformed matrix rejection, and end-to-end CLI runs against synthetic capture
roots (including a malformed-index archive-error case).

## Usage

```
python3 tools/p151_dynamic_evidence_readiness.py run
python3 tools/p151_dynamic_evidence_readiness.py run --captures-root DIR --out PATH
```
