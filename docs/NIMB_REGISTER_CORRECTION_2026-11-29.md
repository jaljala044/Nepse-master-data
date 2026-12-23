# NIMB (security_id 132) — upstream register correction package

Date: 2026-11-29
Status: **AWAITING UPSTREAM FIX** in `jaljala044/nepse-elite-ai-scanner-pro`.
Lifecycle row stays `unverified`; admission unchanged (`admitted=0`).

## Diagnosis (P116 → P118 → P119)

Symbol `NIMB` / security_id 132 is **Nepal Investment Mega Bank Limited**
(NEPSE classification `securityName`, ISIN `NPE028A00008`, CDS ref 103).
ShareHub `lookups/stocks.json` stockId 132 confirms the same entity
(P119). Four independent archives — menaceXnadin, aabishkar2,
kaggle_zeuton, ShareHub monthly LTP — agree on first positive-volume
trade **2023-02-23** (a `verified_open` session). Only Chukul shows bars
from 2012-01-01, consistent with ticker reuse: Chukul retained the prior
security's history under symbol NIMB.

The lifecycle register row itself is inconsistent:

| Field | Current value | Problem |
|---|---|---|
| classification `listingDate` | 1987-08-24 | ~36 years before the entity's 2023 listing |
| classification `tradingStartDate` | 2017-07-23 | predates the bank's 2023 listing; likely a record-keeping artifact of the reused ticker |
| lifecycle note | cites Chukul 2012-01-01 boundary as "not a verified first trade" | correct conclusion, wrong premise — the 2012 bars are a different security |

## Proposed upstream correction (for `nepse-elite-ai-scanner-pro`)

1. Lifecycle coverage input, security_id 132 / NIMB:
   - `valid_from` = `2023-02-23` is **not** yet fail-closed verified —
     four-archive agreement on a `verified_open` session meets the
     `verified_secondary_first_trade_archive_match` bar used for the 40
     promoted symbols, but upstream adjudication should confirm the
     archive-match rule applies post-ticker-reuse.
   - Until then keep `unverified` but rewrite `valid_from_evidence_note`
     to record the ticker-reuse finding (Chukul 2012–2023 bars belong to
     the predecessor security; four archives agree 2023-02-23).
2. Classification-derived fields (`listingDate`, `tradingStartDate`)
   are exchange-API values — do not hand-edit the raw capture; instead
   record the inconsistency in the register notes and flag the API
   fields as suspect for security_id 132 pending NEPSE clarification.
3. Chukul payload `symbols/NIMB.json` should be annotated/split upstream
   so pre-2023-02-23 bars are attributed to the predecessor security,
   not NIMB (Nepal Investment Mega Bank).

## Evidence pointers

- `evidence/pr469_external_lifecycle_sweep_2026-11-29.json` — NIMB
  `dissenting_archives: [chukul]`; four-archive agreement 2023-02-23.
- `evidence/p116_review_candidate_triage_2026-11-29.json` — NIMB
  `TICKER_REUSE_SUSPECTED_CHUKUL_DISSENT`.
- `docs/P119_SHAREHUB_FLOORSHEET_EVIDENCE_2026-11-29.md` — stocks.json
  identity confirmation.
- Chukul payload SHA-256 `5e71f928…` (3,017 bars, 2012-01-01→2026-11-27,
  all positive volume — includes predecessor history).
