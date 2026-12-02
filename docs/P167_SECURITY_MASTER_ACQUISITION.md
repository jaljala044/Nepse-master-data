# P167 — Security-Master Coverage Acquisition

Date: 2026-12-02 · Branch: `agent3/p167-security-master-acquisition`
(stacked on `agent3/p166-admission-integration` @ `3f0a0f58`)
`admitted_records=0` throughout. Review-only acquisition; nothing is
admitted, promoted, or merged.

## Objective

Measure and expand security-identity coverage beyond the 281-record
canonical master (`security_identity_lifecycle_master_2026-11-29.csv`),
which covers **active equities only**. The 2015-onward universe includes
delisted, suspended, merged and renamed securities that the master does
not represent — a survivorship-bias gap for historical OHLCV and sector
work.

## Sources acquired (all public, no credentials)

| Source | Endpoint | Captures |
|---|---|---|
| NEPSE | `/api/nots/security` (all + non-delisted) | 2 |
| NEPSE | `/api/nots/security/{id}` detail for 27 non-active | 27 |
| NEPSE | `/api/nots/company/list` | 1 |
| NEPSE | `/api/nots/security/classification` paginated | ~20 |
| CDSC | `/isinscrip?page=N` (full registry) | ~10 |
| CDSC | `/registeredcompany` | 1 |
| Secondary probes | Merolagani, ShareHub, Chukul, NepseAlpha | 4 |

Every fetch preserves raw bytes, URL, timestamp and SHA-256 in
`evidence/p167_security_master_acquisition/raw/fetch_manifest.json`
(63 primary captures, `errors: []`).

## Results

- **952 unique security symbols** observed across sources
  (extract `p167_security_master_extract_2026-12-02.json`).
- By NEPSE `activeStatus`: **A=546, D=365, S=27, I=3, unknown=11**.
  The canonical master accounts for 281 — all inside the A group.
- **671 symbols not in the canonical master** — predominantly
  delisted (D) and non-common instruments (preference `*PO`, units
  `*SL`/sub-units, bonds `0000xx`). 251 of the new symbols carry ISINs.
- **532 records with ISIN** total (master contributes 281;
  CDSC `/isinscrip` covers 513 symbols). NEPSE classification ISINs and
  CDSC ISINs agree everywhere checked — **0 ISIN conflicts vs master,
  0 field conflicts** across all sources.
- New-vs-master candidates CSV:
  `evidence/p167_new_security_candidates_2026-12-02.csv` (671 rows).

## Secondary sources (T08)

Probed once each, no auth bypass, no purchases:

- **Merolagani** `/stocks` → HTTP 404 (ASP.NET app; no public symbol
  dump at that path).
- **ShareHub Nepal** → Next.js app; `/api/stocks` 404/301, no public
  unauthenticated symbol endpoint discovered.
- **Chukul** → JS app shell only (8 KB), no identity data in HTML.
- **NepseAlpha** → HTTP 403 (access-controlled; not bypassed).
- **ShareSansar** → `/stocks` 404.

NEPSE (the exchange) and CDSC (the central depository) are the
authoritative identity sources and were fully acquired; the secondary
providers add no identity fields beyond them. Their raw probe captures
are preserved under `raw/secondary/` for provenance.

## Handoffs (T09/T10)

`evidence/p167_security_reference_handoffs_2026-12-02.json`:

- **Agent 1 (OHLCV acquisition):** 509 active equities with ISIN —
  eligible identity references for historical bar binding.
- **Agent 6 (sector classification):** 509 active securities with
  identity + sector fields where source-provided.
- **Agent 8 (release candidates):** 251 new-vs-master symbols with
  ISIN, each `PENDING_INDEPENDENT_REVIEW` with restrictions
  (`no_historical_isin_continuity_claim`,
  `no_retrospective_identity_assignment`, `effective_date_unknown`,
  `candidate_only_not_admitted`). Bound to fetch-manifest SHA-256s.

## Limitations (honest)

- **No effective dates** for any acquired identity field — listing and
  trading-commencement dates exist only for the ~546 active securities
  in NEPSE classification; delisted/suspended records carry status and
  identity but no lifecycle dates.
- **Symbol ≠ continuous identity.** Ticker reuse, mergers and
  renames require Agent-4 corporate-action evidence; nothing here
  asserts historical continuity.
- NEPSE detail endpoint rejects active securities (`permittedToTrade`
  field absent for A-status rows) — by design of the API, recorded.
- CDSC `/isinscrip` is a current registry snapshot; no historical
  ISIN-change log was found.

## Files

- `tools/p167_security_master_acquisition.py` — fetch/extract/
  coverage/handoffs pipeline (deterministic; `--no-fetch` replays
  preserved raw captures).
- `tests/test_p167_security_master_acquisition.py` — 5 tests
  (universe merge, ISIN conflict detection, coverage counts,
  determinism, HTML table parsing).
- `evidence/p167_security_master_{extract,coverage}_2026-12-02.json`,
  `evidence/p167_security_reference_handoffs_2026-12-02.json`,
  `evidence/p167_new_security_candidates_2026-12-02.csv`,
  `evidence/p167_security_master_acquisition/raw/` (63+ captures).

## Boundaries

No canonical-master modification, no lifecycle promotion, no ISIN
inference, no signatures, no self-approval, `admitted_records=0`.
