# Official NEPSE/CDSC source access & acquisition readiness — 2026-12-01 (Agent 4)

Scope: unblock P150 real primary-source acquisition for the 77-symbol
cohort (`evidence/p150_symbol_evidence_match_report_2026-12-01.csv`).
Read-only diagnostics and byte-preserving captures only; no intake, no
lifecycle changes, `admitted_records=0`.

## 1. Material correction to the P150 blocker

P150 (`docs/P150_PUBLIC_PRIMARY_SOURCE_CAPTURE.md`,
`evidence/p150_public_source_capture_results_2026-12-01.json`) classified
all official endpoints as network-blocked from the build host. Re-diagnosis
on 2026-12-01 shows that conclusion was **wrong in mechanism**:

- `nepalstock.com.np` API is **reachable from this host**. Bare
  curl/urllib clients are rejected by fingerprint filtering —
  HTTP `401 WARNING: UNAUTHORIZED ACCESS`, or a silent TLS/HTTP stall —
  which P150 recorded as `network_tls_stall`/`connect_timeout`.
- The official API requires the **anonymous token flow** implemented by
  the `nepse-client==0.1.4` package: GET `/api/authenticate/prove`
  (no credentials) → WASM-parsed salts → `Authorization: Salter <token>`
  header + browser-like headers. After that, all tested endpoints return
  HTTP 200 with real data.
- Python urllib additionally fails on this host with
  `CERTIFICATE_VERIFY_FAILED` (local TLS-intercepting agent injects a
  self-signed chain). curl/`nepse-client` (Secure Transport / certifi)
  are unaffected. Diagnostics therefore use curl for plain probes.

Full per-endpoint results:
`evidence/official_source_access_diagnostics_2026-12-01.json`.

## 2. Official endpoint inventory (verified live 2026-12-01)

### NEPSE — `nepalstock.com.np` API (authority: NEPSE)

Access: anonymous `nepse-client` token flow; no user credentials.
Format: JSON (Spring-style pagination for list endpoints).

| Endpoint | Evidence type | Fields | Coverage / limits |
|---|---|---|---|
| `/api/nots/security/classification` | security master classification | id, symbol, isin, listingDate, tradingStartDate, permittedToTrade, instrumentType, activeStatus | 281 equities, 3 pages @ size=100. **Current-state only** — no historical versions; fields can be stale/predecessor (NIMB shows 1987/2017 predecessor dates) |
| `/api/nots/security?nonDelisted=true` | security master list | id, symbol, securityName, activeStatus | 573 rows; all 77 cohort symbols present |
| `/api/nots/company/list` | company register | symbol, names | 652 rows |
| `/api/nots/security/{id}` | per-security detail | securityData, securityMcsData | per-id lookup |
| `/api/nots/market/history/security/{id}?startDate&endDate&size` | per-security daily trade stats | businessDate, totalTrades, totalTradedQuantity, totalTradedValue, OHLC | **~12-month rolling retention** (2025-12 works, 2025-11 empty on 2026-12-01); cannot reach debut eras |
| `/api/nots/news/notice/all` | member notices | noticeHeading/Body/ExpiryDate | 219 notices, Nepali broker-member notices — not listing circulars |
| `/api/nots/holiday/list?year=` | trading calendar | holiday dates | per-year |
| `/api/nots/nepse-data/today-price` | current session prices | symbol rows | current session only |
| `/api/nots/nepse-data/floorsheet` (POST) | daily contract floorsheet | contract-level | **403 Forbidden (nginx)** for anonymous token client — POST endpoints blocked |
| `/api/nots/security/floorsheet/{id}?businessDate=` (POST) | per-symbol historical floorsheet | contract-level | **403 Forbidden** — same block; historical contract tape NOT accessible via API |
| `/api/nots/application/{dividend,agm,reports}` | corporate actions | dividends, AGM, reports | current data; historical depth unverified |

### CDSC — `cdsc.com.np` (authority: Central Depository System & Clearing)

| URL | Status 2026-12-01 | Evidence type |
|---|---|---|
| `https://cdsc.com.np/` | 200 | portal (BS-dated) |
| `/circulars` | 200 | CDSC circulars list |
| `/Home/pressrelease` (also `/pressrelease`) | 200 | press releases, includes 2026 dates |
| `/BondandDebenture` | 200 | bond/debenture instruments |
| `/ipolist` | 200 (transient timeout earlier) | current IPO list |
| `https://iporesult.cdsc.com.np/` | 200 page shell; WAF "Request Rejected" for curl UA | IPO results — needs browser-grade headers |
| `https://www.cdsc.com.np/` | connect timeout | **use apex `cdsc.com.np`, not www** |

CDSC circulars/press releases are the most plausible public source for
listing, suspension, restructuring and ISIN/continuity evidence. Their
historical depth is **unverified** — pages are server-rendered ASP.NET
lists that need per-symbol date-range probing.

### Dead / blocked endpoints (do not retry without new evidence)

- `https://nepse.com.np/` — DNS NXDOMAIN; domain retired.
- `https://newweb.nepalstock.com/` — DNS NXDOMAIN from this network
  (scanner scripts use it as fallback; may resolve elsewhere — GH runner
  check recommended).
- `https://www.nepalstock.com/api/web/notice/` — HTTP 401
  `WARNING: UNAUTHORIZED ACCESS` even with browser UA; app-level
  parameters or session required (`backend/probe_nepse_public_notices.py`
  documents this probe).

## 3. Acquired official artifacts (this execution)

`evidence/captures/official_nepse_2026-12-01/` — fresh security-
classification snapshot via anonymous token flow, raw bytes preserved:

- `classification-page-01..03.bin` + `.fetch.json` (URL, status, SHA-256,
  bytes, server Date, retrieval method `nepse_client_anonymous_token`)
- `capture-summary.json`

Content: 281 equity rows; **all 77 cohort symbols resolved** to current
security id, ISIN, listingDate, tradingStartDate, permittedToTrade,
activeStatus. Per-symbol values in
`evidence/official_source_coverage_matrix_77_2026-12-01.csv`.

Caveat (unchanged): classification fields are current-state. NIMB
correctly demonstrates the hazard — it reports predecessor-era
listingDate=1987-08-24/tradingStartDate=2017-07-23 for successor id 132.
Never use these fields as era-contemporaneous or first-execution proof.

## 4. 77-symbol coverage matrix

`evidence/official_source_coverage_matrix_77_2026-12-01.csv` — per symbol:
cohort, p146 status, fresh classification fields, missing artifacts, and
resolution path per artifact:

- `POSSIBLE_CDSC_PRESS_CIRCULARS_*` (77 symbols — trading-commencement /
  listing notices; 37 also re-listing/restructuring) — needs depth probe.
- `PARTIAL_CURRENT_ISIN_ID_ONLY_ERA_CONTINUITY_UNPROVEN` (50) — current
  ISIN/id known; era continuity unproven.
- `NOT_AVAILABLE_API_IS_CURRENT_STATE_ONLY` (50) — contemporaneous
  era snapshots do not exist publicly.
- `NOT_AVAILABLE_API_FLOORSHEET_POST_403_HISTORY_12MO_ONLY` (27) —
  pre-2012 bulletins unreachable via API.
- `POSSIBLE_NEPSE_APPLICATION_ENDPOINTS_*` (8) — corporate-action records.
- `NOT_AVAILABLE_NO_PUBLIC_ENDPOINT_IDENTIFIED` (8) — ISIN change logs.

All 77 symbols have ≥1 possible/partial path — predominantly CDSC
circular/press depth verification, which is the next acquisition target.

## 5. Acquisition execution plan (for Agent 3's hardened pipeline)

1. **Immediate (works today, this host or GH runner):**
   - `tools/official_nepse_source_probe.py capture` — classification
     snapshots on a schedule; feed `.fetch.json` fragments to P147 intake
     after P151 validation.
   - Extend capture to `security?nonDelisted=true`, `company/list`,
     `holiday/list?year=` — same anonymous flow, GET-only.
2. **CDSC depth probe (new, needed):** enumerate `/circulars`,
   `/pressrelease`, `/ipolist`, `/BondandDebenture` pagination; hash raw
   HTML/PDFs; search per cohort symbol. Determines whether the 77
   POSSIBLE_* paths are real.
3. **NEPSE notice PDFs:** resolve the `/api/web/notice/` 401 (inspect the
   notice SPA's XHR contract) or harvest notice PDFs linked from
   `nepalstock.com.np` pages.
4. **Do NOT rely on:** floorsheet POST endpoints (403), per-security
   history beyond ~12 months, `nepse.com.np`, `newweb.nepalstock.com`
   (unless GH-runner DNS differs — verify once in CI).
5. Intake stays gated: fragments → `p150_public_source_capture.py
   assemble` → `p147_capture_intake.py import` only after Agent 3's
   hardened implementation is validated. `admitted_records=0` throughout.

## 6. Remaining external blockers

- CDSC/NEPSE historical depth for listing & restructuring events —
  needs the depth probe above; owner: whoever operates capture pipeline.
- NEPSE notice-endpoint auth contract (401) — needs SPA inspection.
- Human release-gate approval — unchanged.
- GitHub Actions runner reachability of `newweb.nepalstock.com` and
  CDSC — one workflow_dispatch diagnostic would settle it.
