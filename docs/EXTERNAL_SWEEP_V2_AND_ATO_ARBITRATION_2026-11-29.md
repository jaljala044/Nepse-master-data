# External lifecycle sweep v2 + ATO archive arbitration — 2026-11-29

Two follow-on evidence passes at baseline `d72003a9`.

## 1. External lifecycle sweep v2 — 77 unverified symbols

`tools/external_lifecycle_sweep_v2.py` →
`evidence/pr469_external_lifecycle_sweep_v2_2026-11-29.json`.

Re-runs the external archive sweep for the symbols still `unverified` in
the pinned lifecycle register (was 81 at `13127481`; NMFBS, AHPC, MPFL and
SAIL have since been promoted upstream). Sources, all re-fetched/verified:

- Chukul historydata — 281 staged payloads, SHA-256 verified (payload set
  unchanged between `13127481` and `d72003a9`).
- menaceXnadin `nepse-historical-market-data-csv` — 77/77 raw CSVs.
- Aabishkar2 `nepse-data` — 75/77 (BNL, NLO absent upstream, HTTP 404).
- zeuton Kaggle `nepse-stock-market-data` — zip SHA-256 verified identical
  to the pinned `1b0b85d4…`; `nepse_prices.csv` (531k rows, 1995→2026).
- ShareHub monthly LTP — staged `data/ltp/monthly` cache (2007-01→2026-11).

Session status now uses the **extended 6,964-row calendar** in the scanner
repo (pre-2012 HF-index sessions adopted upstream at `13127481`).

### Results

| class | count |
|---|---:|
| MULTI_ARCHIVE_EXACT_AGREEMENT_VERIFIED_SESSION (5 archives, same first-pos-vol date on verified_open) | 13 |
| PARTIAL_ARCHIVE_AGREEMENT_REVIEW | 64 |

The 13 five-archive agreements: ACLBSL 2020-07-29, HLI 2023-06-22, LSL
2023-08-28, MLBBL 2014-06-26, PMLI 2023-12-19, PRIN 2015-06-04, RIDI
2022-08-15, SALICO 2023-05-15, SGIC 2023-01-23, SJLIC 2023-01-25, SPIL
2023-04-04, SRLI 2023-05-21, UAIL 2023-07-17 — all `verified_open`, all
remain `HOLD` pending primary debut/commencement notices.

**Calendar unblock confirmed**: ADBL best candidate 2010-09-02 and ALICL
2010-05-12 now land on `verified_open` sessions (previously blocked by the
pre-2012 boundary). Archives disagree on exact dates (zeuton/aabishkar2/
sharehub reach back further than chukul/menace which floor at 2012-01-01),
so they stay `PARTIAL_ARCHIVE_AGREEMENT_REVIEW` — but the session-calendar
blocker is resolved.

`test_pr469_external_sweep.py` updated to the v2 report; v1 kept as the
historical 81-symbol snapshot.

## 2. ATO archive arbitration — 1,288 unresolved keys

`tools/ato_archive_arbitration.py` →
`evidence/ato_archive_arbitration_2026-11-29.{csv,json}`.

For every `PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED` key (open == previous
observed close but open > high — the suspected prev-close-open artifact),
the same (symbol,date) was looked up in zeuton and Chukul.

| class | count | meaning |
|---|---:|---|
| ARCHIVE_OPEN_MATCHES_LEDGER | 723 | zeuton replicates the same open>high artifact — shared upstream lineage, not independent confirmation |
| ARCHIVE_DISAGREEMENT_REVIEW | 565 | zeuton has a **geometrically valid, different open** — ledger open likely a prev-close artifact; repair candidate pending official confirmation |

Chukul had no rows for the pre-2012-heavy key set (coverage floor). The
565 `VALID_OPEN_DIFFERS` keys are the actionable subset: zeuton (a
ShareSansar-lineage compilation — secondary, not exchange truth) shows a
valid OHLC where SMC's open is impossible. Official today-price backfill
still required before any field repair; `release_allowed=false`,
`admitted=0`.

## Status

Review-only derived evidence. No calendar, register, or admission changes.
