# P155 — Official-Evidence Discovery and Capture Closure (Agent 4)

Date: 2026-12-01. Branch: `research/v301-master-admission`.
Scope: resolve the two remaining Agent-4 discovery gaps — OCR of the
scanned CDSC merger circular, and coverage probing of the NEPSE
`/api/nots/application/*` endpoints plus document-download paths.
`admitted_records=0` throughout; no lifecycle changes, no promotions.

## Task 1 — OCR of scanned CDSC evidence

Tool: `tools/cdsc_pdf_ocr.swift` — macOS Vision
(`VNRecognizeTextRequest`, accurate, language correction) over
Quartz-rendered pages at 300 dpi. No external installs; Swift 5.7.2 /
macOS 12.7.6. Only `en-US` recognition is supported on this OS
(`supportedRecognitionLanguages` returns 8 languages, none
Devanagari), so Nepali text is romanized/garbled — treated as
low-confidence extraction, not evidence.

Artifact processed: `evidence/captures/cdsc_2026-12-01/rta_merger_2078-03-21.pdf`
(1 page, image scan, sha256 `da391579a1e0…`).

Output (kept separate from source bytes):
`evidence/captures/cdsc_2026-12-01/rta_merger_ocr/page_01.txt` +
`ocr_result.json` (tool, version, timestamp, source sha256, dpi,
languages, per-page char counts, explicit "not verified evidence" note).

OCR verdict: the circular is a **general procedural notice** on
merger/acquisition handling (CDSC Circular 78/02-38 reference, CDSC
letterhead, Putalisadak address, operations@cdsc.com.np). English
fragments confirm procedure content; **no company list, no per-security
records** are present. This is consistent with — and strengthens — the
P153 verdict that public CDSC lists are operational procedures only.
OCR text must not be used as company-specific evidence; no records
promoted.

## Task 2 — NEPSE application endpoint coverage

Tool: `tools/p155_application_endpoint_probe.py` (anonymous
`nepse-client` token flow; raw response sha256 per call).
Evidence: `evidence/p155_application_endpoint_probe_2026-12-01.json`.

Endpoints probed (paths confirmed in nepse-client 0.1.4
`API_ENDPOINTS.json`):

| Endpoint | Result |
|---|---|
| `/api/nots/application/dividend/{company_id}` | 200 for all 77 cohort symbols; 341 rows total |
| `/api/nots/application/agm/{company_id}` | 200; 453 rows total |
| `/api/nots/application/reports/{company_id}` | 200; 1,623 rows total |
| `/api/nots/application/fetchFiles?encryptedId=<real>` | **200, application/pdf, 474,031 bytes** |
| `/api/nots/security/fetchFiles?fileLocation=<real>` | **200, same bytes, same sha256** |
| `/api/nots/news/notice/fetchFiles/<real noticeFilePath>` | **200, application/pdf, 382,653 bytes** |

Invalid-id probes return HTTP 500 (server error on bad input) — real
ids harvested from response payloads are required; 662 document
references (`filePath` + `encryptedId` + `submittedDate`) were
discovered across the cohort payloads.

### Coverage depth

- `reports`: fiscal years **2005-2006 → 2026-2027** across the cohort;
  every symbol has ≥1 report row. Rows carry `fiscalReport`
  (quarter, report type, FY from/to dates, EPS, paid-up capital,
  profit) plus `applicationDocumentDetailsList` with `submittedDate`.
- `dividend`/`agm`: records embed `companyNews` objects whose
  `newsBody` contains fiscal-year and AGM-date mentions (BS and
  Gregorian). Dividend declarations and AGM records are
  exchange-published corporate-action applications.
- Document downloads work **anonymously** — the same token flow that
  reads classification also fetches filing PDFs. This unblocks genuine
  primary-artifact capture for Agent 3's hardened P151 intake: quarterly
  reports, AGM notices, dividend declarations, and member notices are
  downloadable official documents.

### Evidence-class caveat

Application records are corporate-action/application data, not verified
listing/lifecycle events. Embedded `security` objects are
current-state fields (NIMB still shows stale predecessor
`listingDate`/`tradingStartDate`). Dividend/AGM/reports presence can
corroborate that a security existed and was listed in a fiscal year,
but cannot by itself prove debut dates, ISIN continuity, or
restructuring boundaries. `admitted_records=0`.

## 77-symbol matrix update

`evidence/official_source_coverage_matrix_77_2026-12-01.csv` gained
`app_div_rows`, `app_agm_rows`, `app_rep_rows`, `app_doc_count`,
`app_fy_min`, `app_fy_max` per symbol (all 77 probed, all endpoints
200). Aggregate: 341 dividend + 453 AGM + 1,623 report rows; document
references available for download on demand.

## Tests

`test_p155_official_evidence_discovery.py` — 13 tests: summarizer
extraction, record-shape iteration, evidence-file integrity (admitted=0,
all-77 coverage, all-200 statuses, sha256 presence), OCR artifact
hash/metadata/text checks. Result: 13/13 OK; full suite result recorded
in the commit message.

## Remaining blockers / next steps

1. Whether dividend/AGM/report PDFs contain listing/commencement
   evidence requires document-level review — sample downloads are
   proven possible; bulk capture belongs to Agent 3's P151 pipeline.
2. www.nepalstock.com notice API still requires OAuth user session
   (unchanged from P153); the anonymous `/api/nots/*` surface does not
   expose listing circulars.
3. Scanned-PDF OCR is limited to en-US on this host; Devanagari-capable
   OCR would need a newer macOS or external engine if Nepali document
   text is ever required.
