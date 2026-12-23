# P150 — Public Primary-Source Capture & Evidence Intake

**Baseline:** P149 @ `40bfb797` (+ parallel finalize `060e583`).
**Gate outcome:** P146–P149 deliverables verified committed; no P150 work
existed — proceeded. No completed task was re-audited.

## 1. What was built

`tools/p150_public_source_capture.py` — deterministic public-source capture
adapter feeding the hardened P149 intake:

- `fetch` — HTTPS GET via urllib; preserves original response bytes
  byte-identical; records request URL, redirect chain, final URL, HTTP
  status, content type, timezone-aware `retrieved_at`, retrieval method,
  SHA-256, byte size, symbol/security-id/ISIN/effective-date match fields,
  and server-Date future check. Writes `<capture_id>.bin` +
  `<capture_id>.fetch.json` fragment; refuses overwrites.
- `assemble` — merges eligible fragments into a `p147.v1` manifest ready for
  `tools/p147_capture_intake.py import`. Fragments with any
  `validation_problems` are rejected before assembly.
- Guards: https-only; `source_authority=official` restricted to an official
  host allowlist (nepalstock/nepse/cdsc domains); `synthetic` cannot be
  fetched; non-200, empty body, disallowed content type and future server
  dates all flagged as problems → ineligible for intake.

## 2. Live acquisition attempt — BLOCKED (network)

All candidate official endpoints probed 2026-12-01 from the build host:

| Source | URL | Result |
|---|---|---|
| NEPSE API | `nepalstock.com.np/api/nots/security/classification` | TCP connects (182.93.68.4:443) but TLS/HTTP stalls — curl `000` ~17s; urllib `CERTIFICATE_VERIFY_FAILED` (local CA) |
| NEPSE site | `nepse.com.np` | DNS NXDOMAIN from this network |
| CDSC | `www.cdsc.com.np` | connect timeout 30s |
| Mirror host | `www.nepalstock.com.np` | timeout ~15s |

Full diagnostics + reproduction commands:
`evidence/p150_public_source_capture_results_2026-12-01.json`.

**Classification:** `network/build-environment failure`, NOT "source does not
publish" — the API demonstrably serves captures when run from
Docker-capable CI or an unrestricted host (the 2026-11-28 classification
capture exists in-repo as proof the endpoint works).

## 3. Evidence matching

`evidence/p150_symbol_evidence_match_report_2026-12-01.csv` — all 77 queue
symbols: `capture_readiness=NO_MATCHING_IMPORT` (zero official artifacts
acquired). Per-symbol `missing_primary_artifacts` carried forward unchanged.
No date inference; listing/trading-start/first-trade remain distinct fields.

## 4. Tests

`test_p150_public_source_capture.py` — **15 tests, all pass**: authority
classification (official allowlist, secondary, synthetic-ban, https-only),
byte/hash preservation, redirect recording, HTTP-error/empty-body/bad-
content-type/future-date rejection, transport failure, no-overwrite,
fragment→manifest assembly validated through the real P149
`validate_manifest`, problematic-fragment exclusion, symbol match fields.

## 5. Operator path when network is available

```bash
python3 tools/p150_public_source_capture.py fetch \
  --url "https://nepalstock.com.np/api/nots/security/classification?page=0&size=20" \
  --symbol ADBL --document-kind security_classification \
  --security-id 397 --isin NPE001A00005 --out-dir captures/p150/
python3 tools/p150_public_source_capture.py assemble \
  --fragments captures/p150/ --manifest-out captures/p150/manifest.json
python3 tools/p147_capture_intake.py import --manifest captures/p150/manifest.json   # dry-run
python3 tools/p147_capture_intake.py import --manifest captures/p150/manifest.json --apply
python3 tools/p149_capture_archive_audit.py   # must report CLEAN
```

Run from a GitHub Actions runner (`workflow_dispatch`) or any host that can
reach `nepalstock.com.np`. No credentials required for the public API.

`admitted_records=0`; no lifecycle record touched; blocker remains open and
precisely documented.
