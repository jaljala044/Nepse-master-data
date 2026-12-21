# P126 Merolagani datewise probe — 2026-12-21

Live POST probes of the public Merolagani datewise floorsheet endpoint
(`https://www.eng.merolagani.com/Floorsheet.aspx`) for the four
outstanding missing-session tapes in issue #126:

- 2019-09-12, 2020-07-26, 2020-08-26, 2020-08-30

## Result

Every target date returned HTTP 200 with the explicit message
**"Could not find floorsheet matching the search criteria"**
(`divNoData` panel, zero transaction rows).

Positive controls 2026-12-17 and 2026-12-18 returned full floorsheet
tables (500 `<td>`-bearing transaction rows each, e.g. BBC contract
`2026121805008235`), proving the request pipeline retrieves data when
the source holds it.

## Verdict

`ALL_FOUR_TARGET_DATES_NO_DATA` — Merolagani affirmatively has no
floorsheet for these dates. With Sheezh (none), Tek Raj PostgreSQL
`market_trade` (zero matches in 99M COPY lines) and prior Merolagani
datewise queries already exhausted, all known retrieval routes for
these tapes are exhausted. They remain `CONFIRMED_UNAVAILABLE` pending
a newly discovered source. `admitted_records=0`; nothing here admits,
promotes or alters canonical data.

## Files

- `responses/<date>.html` — raw HTTP response bodies (SHA-256 in
  `receipts.json` and `SHA256SUMS.txt`)
- `receipts.json` — per-query metadata: endpoint, method, timestamps,
  hashes, byte counts, verdicts
- `SHA256SUMS.txt` — integrity manifest
