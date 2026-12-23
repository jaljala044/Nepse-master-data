# Missing-data hunt — 2026-11-29

Active recovery attempt for the three documented gaps. Result: two gaps
closed or reduced, one confirmed unrecoverable from public web sources.

## 1. Floorsheet 2012-01 → 2014-05 — CONFIRMED UNRECOVERABLE (public web)

Evidence gathered this session:

- **MeroLagani `Floorsheet.aspx` probed directly** (ASP.NET postback with
  live `__VIEWSTATE`, cookie session, browser UA):
  - `05/05/2014` → DATA (63.4k trades, qty 1,656,197) — matches kaggle start
  - `07/13/2014` → DATA
  - `06/13/2013`, `06/16/2013`, `01/02/2012`, `03/15/2011`, `05/09/2010`,
    `06/15/2013` → all `Could not find floorsheet matching the search
    criteria`
  - Merolagani is the exact source the kaggle archive was scraped from;
    its electronic floorsheet history begins **2014-05-05**.
- **nayanj/NPdata** (R package wrapping official NEPSE endpoints):
  documents official floor sheets "beginning from July 13, 2014" —
  official publication started even later than merolagani's archive.
- HF `urekmazino69` dataset: floorsheet coverage 2024-01-02→2026-08-26.
- Kaggle `viking303/nepse-historical-floorsheet`: 2014-05-05→2026-04-21.
- GitHub searches (NEPSE floorsheet 2010/2011/2012/2013): no dataset
  exists; all repos start ≥2014.
- Wayback Machine CDX query attempted — archive.org temporarily offline;
  even if merolagani pages were snapshotted pre-2014, the site itself
  never served floorsheet data before May 2014, so snapshots cannot
  contain it.
- NEPSE Alpha: 403 (Cloudflare) — could not probe; even if reachable it
  republishes the same exchange tape, which did not exist electronically
  before mid-2014.

**Conclusion**: pre-2014-05 floorsheet transactions were never published
electronically by NEPSE. Only paper/PDF archives may exist (NEPSE
head office, national libraries). Marked `SOURCE_UNAVAILABLE` — this is
a genuine source limitation, not a collection failure. Per spec §3.2,
independently verified OHLCV for 2012–2014-04 must not be blocked by it.

## 2. Official OHLC backfill — PARTIALLY ADDRESSED via new sources

- `nepalstock.com.np` today-price API now returns **401 UNAUTHORIZED**
  for all dates — requires browser-session auth (HAR capture). The
  existing evidence captures (2025-11-27→2026-11-27) remain valid; deep
  backfill still needs a fresh authenticated HAR → **human/external**.
- **NEW SOURCE staged**: `srijankarki07/nepse-data` — 672,401 EOD rows,
  911 symbols, 3,630 sessions, 2011-01→2026-11-27, public GitHub repo,
  daily-updated. Spot-check: **100% OHLC agreement vs zeuton on 16,837
  common 2012–2013 keys** — corroborates the deep-history window and adds
  ~23k rows zeuton lacks in 2012–13.
- **NEW SOURCE staged**: `menaceXnadin/nepse-historical-market-data-csv`
  full clone — adjusted+unadjusted OHLCV (521 symbols), 4 index series,
  13 subindices, `quarterly_reports.csv` (6,892 fundamental rows) →
  `verified/fundamentals/quarterly_reports_menace.csv`.

## 3. Primary debut/relisting notices — STILL EXTERNAL

NEPSE notice archive requires the same authenticated nepalstock session.
No anonymous endpoint found. Scanner-pro `probe_nepse_public_notices.py`
already covers what is publicly reachable.

## Actions taken

- `data/staging/srijan_nepse_data/` (38 MB), `data/staging/menace_full/`
  (63 MB) staged locally (gitignored `data/`).
- `manifests/source_registry.csv` +2 rows, merolagani probe documented.
- `tools/daily_collection.py` now also fetches srijan daily OHLCV.
- `verified/fundamentals/quarterly_reports_menace.csv` published.

## 4. Floorsheet gap-fill sweep (2026-11-30)

Calendar-vs-coverage audit for 2015–2026 found **47 expected-open sessions
with no floorsheet file** in the coverage report. Resolution:

- **44 dates** existed in the pinned `rajeevpaudel/nepse-history` archive
  (staged but absent from the coverage report) → coverage report
  regenerated with all sources (`reports/floorsheet_coverage_by_date.csv`
  now tracks 9 sources: kaggle, hf, yonepse, yonepse_gaps, mazinod13,
  samir, samir_repo, rajeevpaudel, chukul_bydate).
- Of those 44, **13 contain real transaction tapes** (genuine kaggle
  scrape gaps now filled); **31 are header-only placeholders upstream**.
- `2023-11-27` covered by chukul bydate harvest; `2026-10-07/09` by
  samir_repo files (filename off-by-one corrected).

**Hard gap — 31 dates with NO floorsheet tape anywhere** (2015-06-01 →
2020-08-30): all have zeuton+chukul+srijan OHLCV bars (market verifiably
open) but zero transaction data in every accessible source. Probed and
exhausted: merolagani live postback (returns "Could not find
floorsheet" — it is the origin of every floorsheet archive), chukul
(coverage starts 2023), all GitHub floorsheet repos (earliest 2024-01),
nepalstock official API (auth-gated), Wayback Machine (offline /
no on-date snapshots). These dates likely never had floorsheets
published electronically. List + evidence:
`evidence/validation_2015_2026_2026-11-30.json`.

OHLCV validation 2015–2026: 211,326 verified rows, 0 nonpositive
prices, 0 negative volumes, 0 high<low violations, 0 calendar misses.
