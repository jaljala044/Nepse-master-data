# P111 — Consolidated exception evidence consensus matrix — 2026-11-29

`tools/exception_evidence_consensus.py` joins the 1,329-row OHLCV exception
ledger with every preserved secondary-source comparison artifact into one
row per symbol/date key:

- ShareHub monthly-LTP evidence (batches 01–11, missing-key recoveries,
  recent-date comparison)
- Chukul unadjusted OHLCV comparison (P110)
- ShareSansar pinned-history OHLCV comparison (P110)
- April 2026 SamirWagle floorsheet contract aggregates (P109)

Outputs: `evidence/exception_evidence_consensus_matrix_2026-11-29.csv` and
`evidence/exception_evidence_consensus_summary_2026-11-29.json`.

## Consensus distribution

| Keys | Consensus |
|---|---|
| 530 | ShareHub LTP = close; Chukul H/L/C match, open diverges |
| 528 | ShareHub LTP = close; Chukul full OHLC match |
| 183 | ShareHub LTP = close; no Chukul bar (pre-2019 AHPC etc.) |
| 55 | ShareHub LTP differs; Chukul partial match |
| 20 | ShareHub LTP = close; Chukul partial match |
| 11 | All four sources agree (the 2026-04 keys: LTP, Chukul OHLC,
      ShareSansar OHLC, floorsheet contract aggregates) |
| 2 | ShareHub LTP differs; no Chukul bar |

## Reading

- **1,058 keys** have ShareHub LTP equal to the ledger close.
- **1,067 keys** have Chukul high/low/close agreement (539 full OHLC + 528
  where only open diverges); the residual divergence is concentrated in the
  open field and in the 75 partial/no-bar remainder.
- The eleven 2026-04 keys are the only ones with four-source agreement;
  they remain HOLD pending session-scope and lifecycle evidence.
- Consensus labels are evidence descriptors only — no admission, promotion,
  or raw mutation. Admitted count remains 0.
