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

P4.11 checkpoint: the open development PR #469 baseline is pinned at `fa5f83619b66163752fdf01221b8d2b1074eb40d` and preserved under `evidence/pr469_baseline/` with `evidence/pr469_baseline_manifest.json`. `lifecycle_baseline.py` validates the preserved lifecycle/session/event registers and raw-evidence indexes fail-closed; it does not admit records. The earlier `KMCDB` session gap was corrected upstream, and the baseline was refreshed through upstream session adjudication and additional lifecycle promotions; `lifecycle_baseline.py` recognizes `verified_exceptional_open` as a verified-open session status. Current validation is clean: 0 errors, `valid=true`, lifecycle coverage is 204 verified / 77 unverified, admission remains `BLOCKED_PENDING_INDEPENDENT_REVIEW` with 0 admitted records (`evidence/pr469_baseline_validation_2026-11-29.json`). A follow-on external archive sweep over the remaining 81 unverified symbols (Chukul exact bars, menaceXnadin, Aabishkar2, Kaggle zeuton 1995-2026, ibliss NEPSE-Data-Complete, and ShareHub monthly LTP via P113) found no additional fail-closed promotions; derived evidence is in `evidence/pr469_external_lifecycle_sweep_2026-11-29.json` and `docs/EXTERNAL_LIFECYCLE_SWEEP_2026-11-29.md`.

Upstream head `d72003a` (baseline re-pinned; calendar extended to 1997-07-20 via the HF NEPSE index archive — 6,964 sessions, 6,470 verified_open; lifecycle 204 verified / 77 unverified) built on `fa5f8361`, which corrected lifecycle event semantics: `first_executed_trade` is now 69 secondary-archive-corroborated events (each bound to its Chukul payload SHA-256, enforced by `lifecycle_baseline.py`), and 52 `exchange_reported_trading_start_reference` events record the NEPSE tradingStartDate as an exchange reference rather than a first-trade claim. The repeats inventory is now joined: the pinned `repeated-adjacent-ohlcv-candidates` artifact (14985599288, ZIP SHA-256 verified) yields a 148,885-endpoint quarantine feed, so `repeats_quarantine_match` fires. Expanded admission run over 509,277 candidates (exception ledger + ShareSansar 281 symbols + Chukul history) with the repeats feed joined, regenerated at baseline `d72003a` with candidates/assignments split per candidate set to stay under the host file-size limit, plus Chukul↔ShareSansar cross-source keys (154,630 exact OHLC agreements) and 947 source-conflict quarantines: 212,943 Tier A / 35,390 Tier B / 124,299 Tier C / 136,645 Tier D, `admitted_records = 0` (`evidence/admission_tier_summary_2026-11-29.json`).

P115/P116 checkpoint: the HRL 2026-11-19 field conflict is DECIDED — APPROVED low = 480.00 (five-source consensus; record stays `HOLD_FIELD_EVIDENCE_ONLY`, admission unchanged) per `docs/P115_HRL_2026-11-19_DECISION_PACKAGE_2026-11-29.md`. The 22 lifecycle review candidates were triaged in `docs/P116_LIFECYCLE_REVIEW_CANDIDATE_TRIAGE_2026-11-29.md` / `evidence/p116_review_candidate_triage_2026-11-29.json`: 0 promotions, NIMB flagged for upstream review (Chukul payload shows bars from 2012-01-01, contradicting the 2023-02-23 sweep candidate), GBIME/SANIMA candidates predate listingDate. Lifecycle state remains 200 verified / 81 unverified; `admitted_records = 0`. The security-master build (`tools/build_security_master.py`) now emits per-source extract files so `source_record` indexes real source rows instead of self-referencing the candidates file; admission dry-run over 9,795 candidates: 4,942 Tier A, 3,509 Tier C, 1,344 Tier D, 0 admitted (`evidence/exception_admission_tiers_2026-11-29.json`).

Release-gate checkpoint 2026-11-29 (late): the independent human release
gate was applied. Approval submitted by reviewer Jaljala (preserved
verbatim in scanner repo `evidence/tier_a_admission_approval.json`,
commit `ddefe73b`) was placed at `evidence/release_gate_approval.json`
after verifying `request_sha256` = sha256 of
`evidence/exception_admission_tiers_2026-11-29.json` =
`40991066b9739dfae938cdc2befb0843936da09088cb15e79a01143da94174cd`.
`tools/release_gate.py apply` verified all bound tier-assignment hashes
and emitted `evidence/release_admission_2026-11-29.json`:
**213,051 Tier-A records admitted** (`A_VERIFIED_PENDING_RELEASE` only;
B/C/D remain non-admitted research/quarantine). Tier report: A 213,051 /
B 35,400 / C 124,290 / D 153,607 of 526,348 reviewed. Note: any future
admission rerun changes the tier-report sha and requires re-approval.
