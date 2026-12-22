# P91–P95 execution report — 2026-11-28

## P91 — April 2026 contract evidence acquisition

Checked the public SamirWagle/Nepse-All-Scraper repository paths documented in its README for floorsheet files on 2026-04-24, 2026-04-27, 2026-04-28 and 2026-04-29. The four CSV paths exist but returned empty content; their JSON counterparts were not found. Root-level alternate paths were also not found. This is not evidence of zero trades.

Inspected the AnkitSanjyal/nepse-market-data dataset card and file tree. Its authoritative NEPSE floorsheet begins 2026-08-19, so it does not cover April 2026. Its EOD historical table is not a substitute for contract-level executions. Merolagani's datewise floorsheet UI is available, but the public page inspected exposed the current 2026-11-27 date; no queryable dated April contract response was obtained.

Result: April 2026 contract evidence remains unavailable from the inspected public archives. Do not infer pre-opening session, buyer/seller, or executed trade from daily OHLC/LTP/VWAP.

## P92 — Full repeated-pair inventory analysis

Downloaded and revalidated the existing repeated-pair artifact:
- ZIP SHA-256: 4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67
- Rows: 196,784
- Source pair identities: 196,784 unique
- Equity universe: 281 current equity symbols
- Equity pair rows: 150,674 across 275 symbols
- Equity endpoint keys: 114,792
- Equity source split: History Starter 78,868; SMC Data 71,806
- Calendar-day gap: 150,666 gap=1; 4 gap=2; 2 gap=3; 2 gap=4
- Invalid OHLC bounds among equity pair candidates: 2
- Pairs with either endpoint on one of the explicit 2026 closure dates in the reviewed calendar: 12,021; distinct symbol/date closure endpoint keys: 4,444
- Pairs whose date interval crosses an explicit closure date strictly between endpoints: 2
- Exception-ledger overlap: 4 symbol/date keys (AHPC 2011-06-19/20; API 2016-09-03/04)

Important limitation: the 3,630 project-accepted-open rows in the broader baseline are archive-derived and not exchange-certified. The 41 explicit closure rows are a separate tier (40 verified_closed, 1 verified_exceptional_closed). These data do not establish a fully independent all-years exchange session index. Therefore the pair classification is a complete inventory and explicit-closure cross-check, not final adjacent-trading-session proof. No carry-forward disposition or training admission is inferred.

## P93 — 281-equity lifecycle registry

Created evidence/equity_lifecycle_coverage_281_2026-11-28.csv from the 281-row lifecycle input. Counts: 237 unverified effective start dates; 30 secondary first-trade archive matches; 14 secondary notice matches. None is treated as primary independently reviewed effective-date approval. All 281 rows retain blank canonical valid_from/valid_to and HOLD_LIFECYCLE_UNVERIFIED; eligible-session denominators and coverage percentages remain null.

## P94 — Quarantine dry-run reconciliation

Revalidated both source artifacts:
- Exception artifact ZIP SHA-256: c93ead6a5c6e605d7dbc0011e937e699a7bbae58ab692990076f09f207ef3685
- Exception rows: 1,339; unique exception IDs: 1,339; unique symbol/date keys: 1,339
- SocrateAI cross-check rows: 1,339; unique symbol/date keys: 1,339
- Exact exception/cross-check key join: 1,339/1,339; unmatched on either side: 0
- Current 281-equity scope: 1,337 exception keys, including 1,330 quarantined unresolved, 5 user-authoritative evidence dispositions, and 2 NEPSE field-evidence dispositions
- Repeated-pair endpoint keys: 148,885; overlap with exception keys: 4

The 1,339 exception inventory and 1,368 invariant-flag inventory are different scopes and must not be silently merged. This execution did not retrieve or join the separate 1,368 row-level inventory. All unresolved rows remain held.

## P95 — CI and admission

The new lifecycle inventory is committed. The PR workflow file includes P86–P90 modules/tests, but the GitHub connector currently returns no workflow run or status for the previous head. A new PR synchronization event is expected from this commit; CI must be checked again. No raw source file changed; no correction overlay was promoted; admitted count remains zero.
