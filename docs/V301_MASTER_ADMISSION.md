# V3.01 master data admission contract

Status: proposed; no data admitted. Equity-first target: 281 provisional current equities, not a historical universe.

## Inputs and ownership
- nepse-smc-data: historical evidence, lifecycle, calendar and quarantine.
- nepse-history-starter: original historical archive; never overwrite.
- nepse-automation: staged floorsheet captures; production writes remain gated.
- nepse-elite-ai-scanner-pro: eligibility and exception-ledger rules.
- Nepse-master-data: reviewed manifests and eligible derived data only; do not duplicate raw archives.

## Required admission fields
Stable security ID, symbol at trade date, trade date (Asia/Kathmandu), price basis, source repository/ref/path/row, source SHA-256, capture and availability timestamps, rights evidence, session/lifecycle evidence, OHLCV geometry, field-level reconciliation and independent review. Unique business key: stable security ID + trade date + price basis. Conflicting observations retained separately with provenance, never silently deduplicated.

## Release gates
1. Reconcile 1,339 exception ledger with separate 1,368 invariant scope; unknown overlap is not zero.
2. HRL 2026-11-19 low NPR 480.00 is a field-only candidate; preserve original 483.90, no whole-candle promotion.
3. PR #177 and stacked #179 independent approval and exact-head CI.
4. Resolve session/lifecycle evidence and quarantine repeated candidates; 23,377 pairs remain HOLD where unsupported.
5. Require immutable manifest, checksum, row-level exclusion ledger and independent signoff before any publication. No interpolation, forward-fill, raw mutation or recommendation eligibility.

Current admitted records: 0. This document is a proposed contract, not an implemented ingestion pipeline or data-quality certification.

Update 2026-11-29: record-level tiered classification (A verified / B cross-source validated / C partial / D quarantined) is implemented in `master_admission.py`; see `docs/TIERED_ADMISSION_2026-11-29.md`. Tiers govern research use only — `admitted` remains 0 and production release stays gated.
