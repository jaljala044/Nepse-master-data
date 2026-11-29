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

P4.11 checkpoint: the open development PR #469 baseline is pinned at `f4ae5457a43eadc7d8eac10d80f7e695de816ec7` and preserved under `evidence/pr469_baseline/` with `evidence/pr469_baseline_manifest.json`. `lifecycle_baseline.py` validates the preserved lifecycle/session/event registers and raw-evidence indexes fail-closed; it does not admit records. The earlier `KMCDB` blocker (`valid_from=2014-02-05` had no verified calendar session) was corrected upstream in `f4ae5457` — the Chukul 2014-02-05 bar was an inverted-OHLC artifact and the first corroborated session is 2014-02-06. The baseline was refreshed to include upstream commits `de20723e` (P4.11.19 session adjudication: +3 `verified_open`, +2 `verified_exceptional_open`) and `f4ae5457`; `lifecycle_baseline.py` now recognizes `verified_exceptional_open` as a verified-open session status. Current validation is clean: 0 errors, `valid=true`, admission remains `BLOCKED_PENDING_INDEPENDENT_REVIEW` with 0 admitted records (`evidence/pr469_baseline_validation_2026-11-29.json`).
