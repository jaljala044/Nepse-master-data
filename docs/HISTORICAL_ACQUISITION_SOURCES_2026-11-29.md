# Historical acquisition sources — survey and pins (2026-11-29)

Follow-up to `docs/UNVERIFIED_DATA_AUDIT_2026-11-29.md` recommended order.
All items remain research evidence; nothing is admitted.

## Floorsheet backfill

| Source | Coverage | Access | Notes |
|---|---|---|---|
| `Shubhamnpk/yonepse` `data/floor_sheet/daily/` | 665 sessions, 2024-01-01 → 2026-11-27 | public repo + sharehubnepal.com API | Already used in P119; contract-level (qty/rate/amount, no timestamps). Best current coverage. |
| HF `urekmazino69/Nepse-floorsheet-and-indices` `floorsheet/` | 603 sessions, 2024-01-02 → 2026-08-26 | public dataset, verified live (7,034 files) | Redundant with yonepse for 2024+; useful as independent cross-check. |
| HF `…/indices/` | **6,429 trading days, 1997-07-20 → 2026-08-26** | public dataset | NEPSE index snapshots — candidate evidence for extending the verified session calendar **before 2012**, directly relevant to ADBL/AHPC/ALICL (P2 pre-2012 boundary). Requires upstream calendar adjudication before use. |
| `mazinod13/daily-floorsheet-and-indices` | forward-only from 2026-08-26 | GitHub repo | Continuation source; overlaps HF tail. |
| `nepse-floorsheet-archive` (YourZara) | scheduled scraper | GitHub Actions CSV archive | Alternative floorsheet pipeline; unpinned, needs evaluation before use. |
| `nepse-smc-data/tools/capture_p435_authenticated_historical_floorsheets.py` | nepalstock.com historical company floorsheets | public token flow | Per-company floorsheets; heavier, use for targeted symbol/date gaps only. |

Recommended order: (1) pin `yonepse` floor_sheet/daily + `stocks.json`
lookup as the 2024+ floorsheet baseline (P119 already cites it);
(2) evaluate HF `indices/` as session-calendar evidence for pre-2012;
(3) use authenticated capture only for targeted gaps.

## Broker summary backfill

- `nepse-history-starter/scanner_inputs/broker_summary/` covers only
  2026-07-24 → 2026-11-25 (44 dates, already reconciled).
- **No public pre-2026-07-24 broker-summary archive was identified.**
  NEPSE broker-summary endpoints serve recent windows only; yonepse
  `data/other/brokers` is a directory, not turnover history.
- Candidate path: NEPSE official API per-date broker summary pulls
  (upstream `nepse-automation` floorsheet/broker captures) or CDSC/
  NEPSE published reports. Until a pinned archive exists, pre-2026-07-24
  broker summary stays a documented gap — do not synthesize.

## Session calendar extension (new finding)

The 237 `project_accepted_open` sessions and all pre-2012 dates are
outside verified coverage. HF `indices/` daily index files are
independent evidence that the exchange traded on those dates; upstream
session-calendar adjudication could promote verified_open coverage
substantially. This is the highest-leverage next evidence item for both
P2 (pre-2012 lifecycle candidates) and Tier C→A promotion of historical
candidates.
