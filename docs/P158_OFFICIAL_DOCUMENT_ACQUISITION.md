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
- `download` — resumable, bounded-parallel (default 4 workers,
  per-worker pacing `--delay`, `--timeout`, `--max-retries` with
  exponential backoff, `--max-bytes` cap) fetcher. Emits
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

## Acquisition status (live ledger)

`evidence/p158_acquisition_ledger.json` is the authoritative per-reference
audit. As of the first complete pass + retry pass:

- references extracted: **2,842** (all with deterministic ids)
- unique fetch URLs: 2,842
- valid PDFs acquired: ~1,000+ unique payloads (~2 GB, gitignored,
  content-addressed `payloads/content-<sha>.bin`)
- p147.v1 manifest assembly verified end-to-end via
  `p150_public_source_capture.py assemble` (DECLARED_UNATTESTED
  fragments, unchanged contract)
- quarantined: HTML/non-PDF/error bodies — never enter inventory
- `unavailable` entries are transient transport failures and are
  **retried on every resume** (not terminal); the retry pass is
  recovering the large-report tail of the inventory.

The downloader is resumable by design: interrupting and rerunning the
same command skips verified fragments and retries only unfinished or
transiently-failed references.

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
```

Safe to interrupt and rerun: verified fragments are skipped, the ledger
merges prior outcomes (`--no-resume-ledger` resets), payloads are never
overwritten.
