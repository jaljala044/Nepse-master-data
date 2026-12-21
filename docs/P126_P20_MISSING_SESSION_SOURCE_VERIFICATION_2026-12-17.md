# P126 / P20 — Missing-session raw-source verification (2026-12-17)

Scope: issues #126 (P301 follow-up raw-source verification) and #20
(P301 adjudication of the 941 missing chronology-reconciliation dates).
Baseline: PR #125 (`p301/full-date-disposition-2026-12-16`, merged into
`p316/p320-reconstruction-integrity`) and
`evidence/p301_full_session_disposition_2026-12-16.csv`.

## Method

`tools/p126_missing_session_source_verification.py run --staging ROOT...`
resolved every `source_paths` entry of the 941 `MISSING_RECON_OUTPUT_*`
ledger rows against the two authorized private staging roots now mounted
on this machine:

- `/Volumes/Untitled 2/NEPSE/Nepse-master-data/data/staging`
- `/Volumes/Untitled 2/NEPSE/md-p163/data/staging`

For every located artifact it recorded byte length, SHA-256, schema,
row count, distinct symbol count, distinct dates, date-identity check,
duplicate transaction-key count and parse status. CSV (plain/gzip) and
the Chukul `bydate/*.json` transaction-list layout are supported.
Mirror copies under both roots were hashed independently; identical
payloads are recorded per root and are NOT counted as independent
sources.

## Results (941 dates, 1,113 referenced paths, 1,177 path rows)

| Adjudicated disposition | Dates |
|---|---|
| `NO_AUTHORIZED_RAW_SOURCE_PRE_2015` | 909 |
| `DAILY_BARS_VERIFIED_FLOORSHEET_HEADER_ONLY` | 31 |
| `RAW_SOURCES_VERIFIED_PENDING_RECONSTRUCTION` | 1 |

### 909 dates — 2011-01-02 → 2014-12-31

Every ledger source path (srijan daily bars; 140 kaggle floorsheets for
2014 dates) is absent from both authorized staging roots. The staged
OHLCV archives begin at 2014-12-31 18:15 UTC (2015-01-01 NPT) — the
earliest bar in `chukul_historydata` — and the project's 2011–2014 tier
window was purged (`chore/purge-2011-2014`). Absence of artifacts is
recorded as missing evidence, **not** as no-trade.

### 31 dates — 2015-06-01 → 2020-08-30

All are `MISSING_RECON_OUTPUT_FLOORSHEET_SOURCE_PRESENT` rows whose
floorsheet source is `rajeevpaudel_floorsheet_raw`. Verified findings:

- The srijan daily OHLCV file exists in both roots, parses cleanly and
  contains trading rows for the date (e.g. 92 symbols on 2015-06-01,
  120 on 2017-01-11, 191 on 2020-07-26). Daily bars evidence trading.
- The raejeevpaudel floorsheet CSV exists but is **header-only (0
  transaction rows)** in both roots — identical SHA-256 across mirrors.
  This is a suspected scrape/capture gap, not exchange no-trade.
- No other floorsheet archive (kaggle, hf,.samir, yonepse, monthly)
  holds these dates; filename sweep of all staging floorsheet
  directories found only the raejeevpaudel copies.
- Transaction-level reconstruction is impossible from current
  authorized sources; dates remain `MISSING_RECON_OUTPUT`.

### 1 date — 2026-07-24

`RAW_SOURCES_VERIFIED_PENDING_RECONSTRUCTION`: Chukul `bydate` floorsheet
JSON (70,158 transaction records) plus srijan daily bars both verified.
Supplementary (not ledger-referenced) floorsheet hits exist for this
date in `nepse_floorsheet_monthly` and `yonepse_floorsheet_gaps`; they
are recorded here as corroboration context only and were not counted in
the ledger path verification.

## Lineage notes

- `SRIJAN_EOD` daily bars share the NEPSE history-API upstream with
  chukul/menace/aabishkar2/zeuton/sharehub_ltp/sharesansar OHLCV
  archives — one lineage, not independent corroboration.
- Floorsheet transaction captures (kaggle / raejeevpaudel / chukul /
  hf / samir / yonepse / monthly) are the independent evidence class.
- The two staging roots are mirrors: all 64 multi-root path pairs have
  identical SHA-256.

## Controls

- No NO_TRADE inference anywhere; header-only/empty/missing artifacts
  are preserved and flagged.
- No synthetic rows, no interpolation, no canonical admission.
- `admitted_records=0`, `production_activation=false`.
- P301 denominators preserved: 3,576 expected = 2,635 recon output +
  941 missing; 9 extra recon dates remain separately accounted for in
  `p301_extra_recon_dates_2026-12-16.csv`.

## Artifacts

- `evidence/p126_missing_source_paths_2026-12-17.csv` — 1,177 rows, one
  per located/missing artifact copy.
- `evidence/p126_missing_date_adjudication_2026-12-17.csv` — 941 rows,
  one per missing date.
- `evidence/p126_missing_source_verification_2026-12-17.json` — summary,
  staging roots, input ledger SHA-256.
- `tools/p126_missing_session_source_verification.py` — `run`/`validate`.
- `test_p126_missing_source_verification.py` — 16 tests.

Reproduce: `python3 tools/p126_missing_session_source_verification.py
run --staging <root> [<root>...]` then `... validate`.
