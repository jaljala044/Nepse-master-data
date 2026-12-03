# P109 — April 2026 floorsheet acquisition and OHLCV field comparison — 2026-11-29

## Acquisition

The four public floorsheet CSVs previously recorded as empty at the P91
checkpoint now return full content from `SamirWagle/Nepse-All-Scraper`
(`data/floorsheet/floorsheet_YYYY-MM-DD.csv`, `main` branch):

| Date | Git blob SHA | Bytes | Symbols | Contracts |
|---|---|---|---|---|
| 2026-04-24 | aab6fca0a8c5d10c089dd57eb5282a0892a69dc5 | 5,147,007 | 347 | 75,127 |
| 2026-04-27 | d9788e86499f2089d815a8c8d45ecd593a1eb918 | 5,542,138 | 348 | 80,960 |
| 2026-04-28 | 00224c954d743213ac18b4c14ac7f4c8962ee79c | 3,473,037 | 315 | 50,997 |
| 2026-04-29 | f57c113c1301e797135c21c62cd82623948633ed | 5,236,056 | 337 | 77,477 |

Raw files are cached untracked under `data/staging/samir_floorsheet_2026-04/`;
the blob SHAs above are the immutable provenance. The P91 "empty content"
result is superseded: contract-level evidence for these four dates now
exists, though the CSV schema still carries no timestamps, so pre-opening
versus regular-session separation remains impossible from this source.

## OHLCV exception comparison

`tools/april2026_floorsheet_ohlcv_comparison.py` aggregated contract rates per
symbol and compared them with all eleven 2026-04 exception-ledger keys.
Output: `evidence/april2026_floorsheet_ohlcv_comparison_2026-11-29.csv`;
source manifest: `evidence/april2026_floorsheet_manifest_2026-11-29.json`.

Findings (all rows `HOLD_FIELD_EVIDENCE_ONLY`):

- Floorsheet contract-rate maximum equals the ledger high on **11/11** keys.
- Floorsheet VWAP sits close to the ledger close on most keys (e.g. MERO
  725.49 vs 726.0; SPDL 399.73 vs 399.0; RAWA 629.04 vs 630.0), consistent
  with the close field but not proof of it.
- Floorsheet rate minimum is **below** the ledger low on 7/11 keys (e.g. HRL
  659.4 vs 676.1; UAIL 424.9 vs 438.0; API 331.8 vs 340.0). Contract prints
  outside the ledger's low bound are consistent with the known
  session-scope ambiguity (the floorsheet mixes sessions and the CSV has no
  timestamps); they neither confirm nor refute the ledger low.
- Ledger open exceeds the floorsheet rate range on several keys (e.g. MERO
  open 731.1 vs max 730.0; RADHI 780.0 vs 775.0; BGWT 740.0 vs 731.0),
  indicating the ledger open is not a floorsheet contract rate — expected,
  since open is typically an auction/uncross price, not a contract print.

## Safety

No OHLC values changed, no exception rows admitted, no session inference made.
This is field-level corroboration only; the eleven keys remain HOLD pending
session/lifecycle evidence and independent review.
