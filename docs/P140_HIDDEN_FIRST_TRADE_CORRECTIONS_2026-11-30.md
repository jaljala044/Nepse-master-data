# P140 — Hidden-first-trade corrections (coverage-defect suspects)

Date: 2026-11-30
Status: **CORRECTIONS VERIFIED — review-only; `admitted_records=0`.**

Executes the follow-up flagged in P136: the 5 `FALSE_LATE_FIRST_TRADE_POSSIBLE`
suspects are now checked date-by-date against every floorsheet archive.

## Method

`tools/p140_hidden_first_trade_corrections.py` takes each suspect's
`hidden_missing_dates` (defective kaggle dates inside the symbol's
coverage window where the rajeevpaudel lineage shows the symbol trading
but kaggle omits it) and searches **all** staged floorsheet archives —
kaggle, rajeevpaudel, nepse_historical, hf, mazinod13, samir, yonepse
gaps/tail (stockId-mapped), chukul floorsheet — for transactions on
those dates, plus the Chukul historydata bar as single-lineage
corroboration.

## Results — all 5 confirmed

| Symbol | Kaggle-observed first | Corrected earliest | Evidence on hidden date(s) |
|---|---|---|---|
| GLH | 2021-03-17 | **2021-03-16** | rp: 1,019 contracts; chukul bar vol 10,180 |
| GMLI | 2025-02-11 | **2025-02-09** | rp+hf: 49 & 51 contracts on 02-09/02-10; chukul bars both days |
| KSBBL | 2017-09-13 | **2017-09-12** | rp: 55 contracts; chukul bar vol 7,343 |
| MLBSL | 2021-03-17 | **2021-03-16** | rp: 7 contracts; chukul bar vol 30 |
| TSHL | 2023-08-14 | **2023-08-13** | rp: 283 contracts; chukul bar vol 3,951 |

Every corrected date has **both** independent floorsheet transactions
and a matching Chukul daily bar — double-confirmed.

## Interpretation

The kaggle floorsheet lineage's defective dates did not merely pollute
session aggregates — they **hid genuine first trades**, making five
equities' observed first-trade dates falsely late by 1–2 sessions.
Corrected candidates:

- None of the five were P131 proposal-tier candidates (all already sat
  in `EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW` because the archive
  sweep had flagged earlier dates in other lineages).
- The corrections tighten the lower bound of each symbol's trading
  history; upstream lifecycle adjudication should treat the corrected
  dates as floorsheet-verified earliest trades pending primary listing
  evidence.
- GMLI is the largest correction: two consecutive defective dates
  (2025-02-09, 02-10) hid its debut window entirely; true first trade
  2025-02-09 vs observed 2025-02-11.

## Evidence

- `tools/p140_hidden_first_trade_corrections.py`
- `evidence/hidden_first_trade_corrections_2026-11-30.{csv,json}`
  (per-date floorsheet hit counts + Chukul bar values in `detail_json`)
- `test_p140_hidden_first_trade_corrections.py` (5 tests)
- Prior: `docs/P136_..._2026-11-30.md` (suspect identification),
  `evidence/kaggle_floorsheet_coverage_audit_2026-11-30/hidden_first_trade_suspects.csv`
