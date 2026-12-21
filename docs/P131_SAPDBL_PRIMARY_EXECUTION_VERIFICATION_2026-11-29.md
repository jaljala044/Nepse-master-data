# P131 — SAPDBL (SKDBL) primary execution verification (2026-11-29)

Task: verify the primary execution record for SKDBL — the company short
name behind ticker **SAPDBL** (Saptakoshi Development Bank Ltd,
security_id 2860, ISIN NPE276A00011).

## Question

Lifecycle register carried `valid_from = 2019-10-01` at
`verified_secondary_notice`, corroborated by a single archive (Chukul
first positive-volume bar). The note flagged the weakness: "Single-archive
corroboration — project OHLCV window (2024-03+) postdates listing."

## Primary evidence found — NEPSE floorsheet contract tape

The kaggle floorsheet mirror (`NEPSE_data/2019/`) covers the listing window
and carries contract-level rows:

| Date | SAPDBL contracts | Price band | Volume |
|---|---|---|---|
| 2019-09-30 (tradingStart / listing+1) | **0** | — | 0 |
| **2019-10-01** | **12** | 130.00–141.00 | **273** |
| 2019-10-02 | 22 | 125.00–132.00 | 3,134 |
| 2019-10-03 | 15 | 127.00–131.00 | 1,384 |

Contract IDs on 2019-10-01 (e.g. `2019100101003229`) are genuine
session-unique exchange contract numbers.

## Cross-source agreement (2019-10-01)

| Source | Open | High | Low | Close | Volume |
|---|---|---|---|---|---|
| Floorsheet tape (12 contracts) | — | 141 | 130 | — | 273 |
| srijan daily OHLCV | 141 | 141 | 130 | 130 | **273** |
| ShareHub monthly LTP | — | — | — | 130 | **273** |
| Chukul first bar | — | — | — | — | positive-vol 2019-10-01 |

Volume 273 matches the contract-tape share count **exactly** on three
independent surfaces; H/L band matches srijan's 130/141. ShareHub's
September cache contains no SAPDBL series at all — corroborating zero
trading on listing day 2019-09-30.

## Verdict

**PRIMARY_EXECUTION_VERIFIED** — first executed trade is **2019-10-01**,
consistent with the existing `valid_from`. The classification
`listingDate 2019-09-29` / `tradingStartDate 2019-09-30` are exchange
reference dates; no contracts executed until 2019-10-01.

Upstream lifecycle note updated (`00df4f98`) to record contract-level
corroboration; `valid_from` and evidence status unchanged
(`verified_secondary_notice` — no primary-notice status exists in the
register vocabulary; the floorsheet tape is primary-origin market data
delivered via mirror).

Evidence: `evidence/sapdbl_primary_execution_verification_2026-11-29.json`
(input files SHA-256 pinned). Baseline re-pinned; admission feeds
byte-identical → tier report unchanged (A 225,250 pending gate
`44e8cf76`).
