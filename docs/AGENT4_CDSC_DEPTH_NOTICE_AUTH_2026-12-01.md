# Agent-4 P153 — CDSC historical depth & NEPSE notice authentication — 2026-12-01

Follow-up to `OFFICIAL_SOURCE_ACCESS_READINESS_2026-12-01.md` (commit
`60aa5e8`). Read-only; no intake, no lifecycle changes,
`admitted_records=0`.

## 1. CDSC depth verdict: SHALLOW for equity lifecycle

Captured 12 pages + 1 circular PDF under
`evidence/captures/cdsc_2026-12-01/` (manifest.json with SHA-256 per
file). Findings:

| Section | Rows | Content | Lifecycle value |
|---|---|---|---|
| `/circulars` | 34 (+33 PDFs) | operational procedures: fees, demat, client mapping, corporate-action *procedures*, death/BO-BO transfer | none per-company |
| `/circularCM` `/circularDP` `/circularRTA` `/circularbank` | 6/8/5/1 | member-type circulars; RTA has merger-unified-trading (2078-03-21 ≈ 2021-06) and bonus/right-after-BO-BO (2079-04-23) *procedure* circulars | procedures only |
| `/Home/pressrelease` | 51 (+50 PDFs) | PR (Global Money Week etc.) | none |
| `/BondandDebenture` | 83 | debt instruments w/ ISIN, RTA, amounts | debt only |
| `/ipolist` | 6 | current IPOs (AEL, KPLL, NABILGF) | current window only; zero cohort symbols |
| `/tmpannualevent`, `/cdsgallery` | — | internal events, photos | irrelevant |
| `iporesult.cdsc.com.np` | — | WAF "Request Rejected" for curl UA | needs browser-grade headers |

- BS-dated coverage ≈ AD 2014–2026 but content is procedural, not
  per-security event records.
- Captured `rta_merger_2078-03-21.pdf` (sha256 `da391579…`, 329,862 B):
  the merger/acquisition unified-trading circular is **image-scanned —
  no text layer**. Company lists, if any, require OCR; residual
  uncertainty documented, not assumed empty.
- **No public CDSC listing of per-company listing dates, ISIN
  assignments/changes, symbol/name changes, or merger/restructuring
  records was found.** The 77-symbol matrix's CDSC-based `POSSIBLE_*`
  paths are downgraded to `COVERAGE_GAP` (see matrix update).

## 2. NEPSE notice endpoint — BLOCKED_AUTH

- SPA-discovered real path: `https://www.nepalstock.com/api/web/notice/all?page=N`
  (bare `/api/web/notice/` also 401s).
- 401 `WARNING: UNAUTHORIZED ACCESS` persists with browser UA and
  correct path. The www.nepalstock.com Angular app uses **OAuth user
  sessions** (refresh-token flow, `Authorization` header) — a different
  auth realm from the anonymous `nepalstock.com.np` Salter-token API.
- The anonymous token flow **does not legitimately apply**; no bypass
  attempted. Access requires authorized user credentials — not held.
- Alternative already working: `nepalstock.com.np/api/nots/news/notice/all`
  (219 member notices, no auth) — but covers broker/member notices, not
  listing circulars.

## 3. 77-symbol coverage matrix (updated)

`evidence/official_source_coverage_matrix_77_2026-12-01.csv` now carries
`cdsc_depth_2026_12_01=SHALLOW_OPERATIONAL_ONLY` and
`notice_endpoint_2026_12_01=BLOCKED_AUTH_OAUTH_USER_SESSION_REQUIRED`.
Resolution paths after verified depth:

- `COVERAGE_GAP_CDSC_...` ×114 artifact-rows (77 commencement + 37
  re-listing/restructuring)
- `PARTIAL_CURRENT_ISIN_ID_ONLY_ERA_CONTINUITY_UNPROVEN` ×50
- `NOT_AVAILABLE_API_IS_CURRENT_STATE_ONLY` ×50
- `NOT_AVAILABLE_API_FLOORSHEET_POST_403_HISTORY_12MO_ONLY` ×27
- `POSSIBLE_NEPSE_APPLICATION_ENDPOINTS_*` ×8 (depth still unknown)
- `NOT_AVAILABLE_NO_PUBLIC_ENDPOINT_IDENTIFIED` ×8

Symbols with ≥1 possible/partial path: **50** (down from 77 — the CDSC
paths did not survive depth verification).

## 4. Evidence artifacts

- `evidence/agent4_cdsc_depth_and_notice_auth_2026-12-01.json` — full
  findings record.
- `evidence/captures/cdsc_2026-12-01/` — 12 HTML pages + headers +
  manifest.json (sha256/bytes/status per page) + merger circular PDF +
  `.fetch.json` provenance.
- Updated `evidence/official_source_coverage_matrix_77_2026-12-01.csv`.

## 5. Remaining blockers / next tasks

1. NEPSE listing/commencement circulars for the 77 cohort — requires
   either authorized www.nepalstock.com credentials or another official
   publication channel (NEPSE website notice PDFs may be reachable via
   `nepalstock.com.np` notice fetch-files endpoints — unverified).
2. OCR pass on image-scanned CDSC circular PDFs if company lists are
   suspected inside (merger circular is the only lifecycle-relevant one).
3. `/api/nots/application/{dividend,agm,reports}` historical depth probe.
4. GitHub Actions runner check for `newweb.nepalstock.com` DNS and
   CDSC/iporesult WAF behavior.
5. Agent 3 intake remains gated on P151/P152 validation; all captures
   here are review-only fragments, `admitted_records=0`.
