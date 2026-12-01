# P120 — Two-site conformity consensus (owner rule)

Date: 2026-11-29
Rule (owner-directed): if any two independent sites conform on the same
symbol-date, mark PASS and allow the key to move forward.
Tool: `tools/two_source_consensus.py`
Output: `evidence/two_source_consensus_2026-11-29.csv` + `_summary_...json`

## Agreement levels

- `ohlc` — O/H/L/C reproduced exactly
- `hlc` — H/L/C exact; open divergence treated as the documented archive
  ATO/previous-close artifact, not a conflict
- `close` — close only (ShareHub monthly LTP, floorsheet VWAP proximity)

## Sites evaluated (local pinned evidence only)

chukul (full OHLC), sharesansar (full OHLC), sharehub_ltp (close),
samirwagle_floorsheet + sharehub_floorsheet (contract OHLC proxy,
2026-04), binayabaral archive.

Not fetched (no bulk per-date historical OHLC available locally):
merolagani, nepsealpha (no bulk historical API), menaceXnadin,
aabishkar2, kaggle_zeuton per-date bodies (sweep retained aggregates
only). Their first-trade-date agreement is already recorded in the P116
sweep for lifecycle purposes.

## Result over 1,329 exception keys

| Verdict | Keys | Meaning |
|---|---|---|
| PASS_OHLC | 530 | ≥2 sites reproduce full OHLC |
| PASS_HLC | 506 | ≥2 sites reproduce H/L/C (open = ATO artifact) |
| PASS_CLOSE | 221 | ≥2 sites reproduce close only |
| FAIL | 72 | <2 conforming sites |
| **PASS total** | **1,257** | **94.6%** |

FAIL concentration: SKBBL 26, AHPC 16, MERO 14, API 7, SPDL 7, HIDCL 2 —
mostly 2015–2018 dates where Chukul coverage is absent and only
ShareHub LTP (close) exists; pre-2012 keys lack any second site.

## Effect

PASS verdicts are recorded as evidence for moving forward; they do not
themselves admit records — admission still flows through the release
gate (`tools/release_gate.py`). FAIL keys remain quarantined pending
additional sites (Merolagani/NEPSEAlpha spot checks or broker records).
