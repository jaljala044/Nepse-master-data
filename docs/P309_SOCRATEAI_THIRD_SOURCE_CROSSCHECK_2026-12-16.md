# P309 SocrateAI third-source cross-check

Pinned five? No: **nine** daily unadjusted OHLCV files from SocrateAI source commit `30de6352e254d19c7fd5758225c625ed4999dbbb` were checked against the 14 P307 audit-pass gap IDs (16 P306 field candidates).

The nine files contain 603 rows total; all symbols are unique, all dates match, and numeric/OHLC geometry checks pass. Each source file is pinned by SHA-256 and Git blob SHA-1.

| Cross-check result | Fields |
|---|---:|
| SocrateAI matches P213 reconstruction | 13 |
| SocrateAI matches Chukul/control | 2 |
| SocrateAI matches neither | 1 |
| P306 proposed values that contradict P306's two-source majority | 10 / 16 |

The one neither-match is NMB low on 2015-11-29: recon 274, control/Srijan 404, SocrateAI 415. This is an unresolved third value.

**Important:** SocrateAI is recorded as `THIRD_PARTY_OHLCV_ONLY`, `lineage_independence=NOT_ESTABLISHED`, `vote_eligible=false`. It is not a floor-sheet source and is not an independent vote until its upstream provenance is established. No winner is selected, no correction is proposed, and `admitted_records=0`.

The cross-check strengthens the reason to keep P309 blocked: the source package contains 10 proposals that contradict its own two-source majority, and the third-party OHLCV cross-check does not uniformly support those proposals.
