# P158 — Official NEPSE Filing Acquisition, Preservation & Intake Handoff

Date: 2026-12-01. Branch: `research/v301-master-admission`.
Agent 4 scope: **acquisition and preservation only** — no admission,
no lifecycle inference, no identity resolution, `admitted_records=0`.

## What was built

`tools/p158_official_document_acquisition.py` with three commands:

- `inventory` — re-fetches `/api/nots/application/{dividend,agm,reports}/{company_id}`
  for all 77 cohort symbols via the anonymous nepse-client token flow,
  extracts every `applicationDocumentDetailsList` entry into a
  deterministic reference (`reference_id` = sha256 of
  endpoint|company_id|record_id|doc_index|identifier), and writes
  `evidence/p158_document_reference_inventory.json`.
- `download` — resumable, bounded-parallel fetcher. Default is
  `--workers 4` with per-worker pacing `--delay 0.6`, `--timeout 60`,
  `--max-retries 3`, `--max-bytes 50 MiB`. **Aggregate request rate is
  bounded by workers ÷ delay per worker** (default ≈ 6.7 req/s ceiling),
  but observed throughput is server-latency/bandwidth-bound
  (~0.5–2 MB/s aggregate); higher worker counts do not increase it.
  Actual acquisition runs: bulk pass `--workers 8 --delay 0.4`,
  throttle-recovery pass `--workers 4 --delay 0.8 --max-retries 4`
  (the tool default worker count). The ledger records the
  `workers`/`delay_s`/`max_retries`/`timeout_s`/`max_bytes` of every
  run. Emits
  p150/p147-compatible fragments: `fragments/<capture_id>.fetch.json`
  plus content-addressed payloads `payloads/content-<sha256[:24]>.bin`.
- `assemble` — thin wrapper over `tools/p150_public_source_capture.py
  assemble` producing the unchanged `p147.v1` intake manifest.

## Reference reconciliation (Task 1)

P155 reported `document_refs_discovered: 662` — that was a **sampling
artifact**: `_summarize` capped `sample_documents` at 3 per
endpoint per symbol (77 × 3 × 3 ≈ 693). The true inventory extracted
**2,842 document references / 2,842 unique fetch URLs** across
341 dividend + 453 AGM + 1,623 report rows. No reference lacks a
fetch identifier; every reference has a deterministic id.

## Preservation & integrity rules

- Raw bytes written once at a content-addressed path; identical bytes
  across different URLs/records deduplicate to one payload while every
  reference keeps its own `capture_id`, URL and `.fetch.json`
  provenance (`duplicate_content` ledger outcome).
- Resume: an existing fragment whose payload hash verifies is skipped
  (`skipped_existing`); interrupted runs continue without overwrite.
  Ledger (`evidence/p158_acquisition_ledger.json`) is flushed every 25
  completions and records every attempted reference's outcome:
  `downloaded | duplicate_content | unavailable | invalid |
  quarantined | skipped_existing`.
- PDF validation is structural, not status-based: `%PDF-` magic, pypdf
  parseability (≥1 page), `%%EOF` within the tail. HTML error pages,
  JPEG/other binaries and truncated files are `quarantined` in the
  ledger and never enter the valid-PDF inventory or the p147 manifest.
- `server_date_future`, content-type allowlist (pdf/octet-stream),
  empty-body and size-cap checks mirror the P150 contract.
- Non-2xx/5xx/429 retry with backoff; other 4xx are terminal
  (`unavailable`). No OAuth/WAF/rate-limit evasion — the anonymous
  Salter token flow only.

## Intake compatibility (Task 9)

Fragment schema is identical to `p150_public_source_capture.py fetch`
output (`capture_id`, `request_url`, `final_url`, `redirects`, `hops`,
`http_status`, `content_type`, `retrieved_at`, `retrieval_method`,
`capture_environment`, `source_authority=official`, `document_kind`,
`symbol`, `security_id`, `isin`, `effective_date` (= document
`submittedDate`, observed metadata only), `sha256`, `byte_size`,
`validation_problems`, `raw_path`) plus a `p158` block carrying
`reference_id`, `record_id`, `endpoint`, `news_type`, `report_type`,
`fiscal_year`, `document_type`. Assemble rejects any fragment with
non-empty `validation_problems`, so quarantined items cannot enter the
manifest. P154/P156/P157 attestation flow is untouched — fragments are
`DECLARED_UNATTESTED` unless an operator key signs them later.

## Storage & git policy

`evidence/captures/p158_nepse_filing_2026-12-01/acquisition/`:

- `fragments/*.fetch.json` — committed (small, full provenance).
- `payloads/*.bin` — **gitignored** (multi-GB bulk, regenerable by
  rerunning `download`; consistent with repo convention for large
  regenerable artifacts). The acquisition ledger + inventory preserve
  every hash so regenerated payloads verify byte-identically.
- `evidence/p158_payload_accessibility_manifest_2026-12-01.json` —
  committed index mapping every payload to sha256, size, path and all
  capture/reference/symbol associations (see Agent 3 section below).
- `evidence/p158_document_reference_inventory.json`,
  `evidence/p158_acquisition_ledger.json` — committed.

## Limitations

- `document_kind` is `corporate_action` (dividend/agm endpoints) or
  `other` (reports); finer classification requires document-level
  review — explicitly Agent 3's job.
- `security_id`/`isin` on fragments come from the coverage matrix
  (current-state fields); `*_observed` fields inside inventory
  references record what the API embedded at fetch time.
- No inference of listing dates, ISIN continuity, mergers or lifecycle
  status is made or permitted from these filings.
- www.nepalstock.com OAuth notice API remains out of scope (P153).

## Acquisition status (final, 2026-12-01)

`evidence/p158_acquisition_ledger.json` is the authoritative per-reference
audit. Final outcome for all **2,842** references:

| Outcome | References |
|---|---|
| downloaded (new valid PDF) | 2,668 |
| duplicate_content (shared payload) | 67 |
| skipped_existing (verified on resume) | 45 |
| quarantined (non-PDF/error body) | 61 |
| unavailable | 1 |

- **2,780 references → 2,780 p147.v1 captures** in
  `evidence/p158_intake_manifest_2026-12-01.json` (all
  DECLARED_UNATTESTED; assemble verified end-to-end).
- **2,711 unique payload objects**, ~5.1 GB on disk
  (content-addressed, gitignored); 5.58 GB summed over references
  including duplicates. Payload↔capture/reference/symbol index:
  `evidence/p158_payload_accessibility_manifest_2026-12-01.json`.
- The single `unavailable`: EDBL AGM doc submitted 2021-09-08 —
  HTTP 500 on **both** `encryptedId` and `fileLocation` fetch paths
  (genuinely unavailable server-side, not transient).
- Quarantine reasons: 57 bodies failing PDF magic+EOF+parse
  (HTML/error/JPEG content), 4 missing EOF marker.
- Run configurations used: bulk `--workers 8 --delay 0.4`, recovery
  `--workers 4 --delay 0.8 --max-retries 4`, final `--workers 4
  --delay 0.6 --max-retries 4` (tool default = 4 workers; aggregate
  pacing is latency/bandwidth-bound, not worker-bound). An
  `encryptedId`→`fileLocation` fallback was added mid-run for expired
  document tokens; the one true failure above exhausted both paths.
- ~43 orphan payload files exist from interrupted early runs (bytes
  written before their fragment); they are unreferenced, harmless, and
  excluded from both manifests.

## Operational rerun

```bash
python3 tools/p158_official_document_acquisition.py inventory
python3 tools/p158_official_document_acquisition.py download \
  --inventory evidence/p158_document_reference_inventory.json \
  --out-dir evidence/captures/p158_nepse_filing_2026-12-01/acquisition \
  --delay 0.4 --workers 4 --timeout 60
python3 tools/p158_official_document_acquisition.py assemble \
  --out-dir evidence/captures/p158_nepse_filing_2026-12-01/acquisition \
  --manifest-out evidence/p158_intake_manifest.json
python3 tools/p158_official_document_acquisition.py payload-manifest \
  --out-dir evidence/captures/p158_nepse_filing_2026-12-01/acquisition \
  --manifest-out evidence/p158_payload_accessibility_manifest_2026-12-01.json
```

### Agent 3 retrieval & verification

Payload `.bin` files are **not in git** (bulk, regenerable). On this
host they live at
`evidence/captures/p158_nepse_filing_2026-12-01/acquisition/payloads/content-<sha256[:24]>.bin`.
`evidence/p158_payload_accessibility_manifest_2026-12-01.json` lists
every payload's sha256, byte size, repo-relative `raw_path`, and all
`capture_id`/`reference_id`/`symbol`/`endpoint` associations. To
verify a file:

```bash
cd evidence/captures/p158_nepse_filing_2026-12-01/acquisition
shasum -a 256 payloads/content-<sha>.bin   # must equal manifest sha256
```

Each `fragments/<capture_id>.fetch.json` carries the full provenance
(request/final URL, status, content type, retrieval timestamp, method,
source_authority=official, symbol, security_id, isin, submittedDate as
`effective_date`, byte_size, sha256, validation_problems, raw_path, and
the `p158` reference block). Quarantined/invalid references have ledger
outcomes only — no fragment, no payload.

Safe to interrupt and rerun: verified fragments are skipped, the ledger
merges prior outcomes (`--no-resume-ledger` resets), payloads are never
overwritten.
