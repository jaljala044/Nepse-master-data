# Tier B — research-grade validation scope (R9)

Date: 2026-11-29

## What Tier B means

`B_CROSS_SOURCE_VALIDATED_RESEARCH` rows passed every per-record check
(geometry, identity, point-in-time, source-record integrity) **and**
reproduce an independent secondary archive's OHLC exactly on the same
(symbol, date) key — Chukul or ShareSansar full-OHLC agreement per
`evidence/exception_evidence_consensus_matrix_2026-11-29.csv` /
`cross_source_history_keys`.

Tier B is **research-grade only**: controlled research and backtesting.
It is not production admission — `admitted` remains 0 for every tier
until `evidence/release_gate_approval.json` is signed.

## Current extent (post-official-feed rerun)

- **21,059 rows**, all in the `sharesansar_history` candidate set
- **77 distinct symbols**
- Date coverage **2024-03 → 2025-11** (ShareSansar pinned-history window)
- Verified by `test_tier_b_official_resolution.py`: every B row sits on
  an exact-agreement cross-source key

## Caveats for downstream consumers

1. Tier B validates the OHLC quad against a *secondary archive*, not
   the exchange. The NEPSE official today-price feed covers only
   2025-11-27 → 2026-11-27; B rows predate it.
2. The open-field defect (ledger open = previousDayClose) is documented
   for exception-ledger keys; ShareSansar B rows are a different source
   and are not implicated, but consumers should still treat open values
   as archive-reported.
3. Rows overlapping the `nepse_official` candidate set on the same
   (security_id, date) key were quarantined as
   `duplicate_or_conflicting_business_key` — official-primary
   supersession for 2025-11+ is an open adjudication (next-10 #2).
4. Lifecycle status is verified for these symbols/dates via the PR #469
   baseline (204 verified equities), but Tier B does not assert
   production lifecycle correctness.

## Promotion path

Tier B → Tier A requires the independent release gate
(`tools/release_gate.py apply` after human approval). Tier B → corrected
production data additionally requires upstream ledger/archive repair
for the documented open-field defect.
