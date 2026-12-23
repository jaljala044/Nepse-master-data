# HANDOVER → Agent 8 (Canonical Generation Construction)

From: Devin cross-repository gap audit, 2026-12-07.
Branch: `devin/p0-cross-repository-historical-gap-audit`.

## Decisions requested

1. **34,362 turnover candidates (rank 1).** Agent-3 overlay
   `turnover_evidence_overlay_2026-12-05a.csv` (sha256 `4c5e84ec…09b9a`)
   marks these `AVAILABLE_NOT_IMPORTED` — ≥2 floorsheet sources
   Decimal-exact. Adjudicate into successor generation turnover sidecar.
   Per-record detail: `missing_turnover_records.csv` filtered on
   `gap_classification=AVAILABLE_NOT_IMPORTED`.

2. **177,974 dedup rows ledger coverage (rank 2).** The entire
   `agent6_deduplicated_research_bundle` population (159,442 nonuniverse
   + 18,532 historydata-recovered, 258 symbols) is absent from the
   211,311 ledger. This is the structural blocker behind the CA-196
   cohort (24 symbols / 196 keys). Decide: extend ledger coverage,
   certify as research-only permanently, or split populations.
   Evidence: `agent8_data001_data009_residual_closure_2026-12-07.json`,
   `missing_ohlcv_records.csv` (`missing_field=canonical_admission`).

3. **160 canonical-missing OHLCV dates (rank 3).** All have physical
   research coverage (150 dedup, 9 srijan-only, 1 overlap). Thursday-
   dominant pattern 2024-03→2026-06 (92 Thursdays) suggests a systematic
   candidate-source gap, not random absence — worth a root-cause check
   before import. List: `ohlcv_turnover_audit_summary.json` →
   `open_sessions_missing_canonical_ohlcv`.

4. **636 restricted floorsheet rows** stay QUARANTINED pending Agent-5;
   do not promote. 12 unresolved-restricted dates remain excluded from
   broker+market series (P346 propagation verified).

## Do NOT do

- No promotion of single-source turnover (88,560) without second-source
  evidence or explicit policy.
- No zero-filling of the 3,143 no-coverage turnover records.
- No merge/deploy; admitted_records stays 0.

## References

- `evidence/historical_gap_audit_2026-12-07/consolidated_data_recovery_backlog.csv`
- `historical_data_gap_audit.json`, `AUDIT_REPORT.md`
