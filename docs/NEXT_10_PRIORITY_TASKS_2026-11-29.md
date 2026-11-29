# Next 10 priority tasks — 2026-11-29

Sequenced after the session-calendar extension, gap/upgrade adjudication,
Chukul corroboration, and HF floorsheet staging. All items are review-only;
`admitted=0`, `canonical_promotion_allowed=false` until human release-gate
approval.

| # | Task | Repo | Status |
|---|---|---|---|
| 1 | Validate HF floorsheet staging (603 files, 2024-01→2026-08) | master-data | done — 603 files / 49.7M rows / 0 bad (`evidence/hf_floorsheet_staging_validation_2026-11-29.json`) |
| 2 | Floorsheet-vs-broker_summary/OHLCV reconciliation for covered dates (P7/P8 quantification) | master-data | done — `tools/floorsheet_exception_join.py` (N-A); 10/11 opens outside floorsheet range → ATO evidence needed |
| 3 | Equity-only repeat-pair matrix (join instrument type) | master-data | done — `evidence/repeat_pair_adjudication_equity_only_2026-11-29.csv` |
| 4 | Unverified-lifecycle (77) vs pre-2012 calendar candidate impact analysis | master-data | done — `docs/N3_N4_REPEAT_AND_LIFECYCLE_IMPACT_2026-11-29.md` |
| 5 | Release-gate checklist/template (approval artifact spec, not approval) | master-data | done — `docs/N5_RELEASE_GATE_CHECKLIST_2026-11-29.md` |
| 6 | Scanner sync to head 13127481 + refresh identity/lifecycle/calendar reports (calendar now 6,964 rows) | scanner-pro | pending |
| 7 | P4 invalid-row remaining 8 symbols — retrieve 1,339-record ledger artifact or document blocker | scanner-pro | pending |
| 8 | Two-source gate validator (assert ≥2 independent sources per resolved disposition) | scanner-pro | pending |
| 9 | Gap-key per-stock join with lifecycle/calendar status (prioritize missing-date resolution) | scanner-pro | pending |
| 10 | Status/next-phase doc refresh + commit batch | both | pending |

External/human blockers unchanged: primary NEPSE evidence for pre-2015 gaps/upgrades
and 77 unverified lifecycle equities; human release-gate approval.

## Next 10 (N1–N10) — after tasks 1–5

| # | Task | Repo | Status |
|---|---|---|---|
| N1 | Scanner sync to head `d72003a`/`13127481` + refresh identity/lifecycle/calendar reports (calendar now 6,964 rows) | scanner-pro | pending |
| N2 | P4 invalid-row remaining 8 symbols — retrieve 1,339-record ledger artifact or document blocker | scanner-pro | pending |
| N3 | Two-source gate validator (assert ≥2 independent sources per resolved disposition) | scanner-pro | pending |
| N4 | Gap-key per-stock × lifecycle/calendar join (prioritize missing-date resolution) | scanner-pro | pending |
| N5 | Release-gate approval prep — human-signed `release_gate_approval.json` per `docs/N5_RELEASE_GATE_CHECKLIST_2026-11-29.md` | master-data | human |
| N6 | Verify pre-2012 calendar adoption upstream (6,964-session calendar vs 3,080 candidates) | master-data | done — pre-2012: 3,066 verified_open + 1 project_accepted_open adopted; post-2012: 3,897 rows (3,404 verified_open) |
| N7 | Re-run external lifecycle sweep at `d72003a` for 77 unverified (`test_pr469_external_sweep` red until archive fetch) | scanner-pro | blocked-network |
| N8 | ATO/auction open-field certification — **official resolution done for covered keys**: `tools/nepse_official_field_resolution.py` vs pinned NEPSE today-price capture → all 11 modern keys `OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH` (ledger open = previousDayClose, h/l/c match official). Remaining 1,318 keys predate the 2025-11-27 capture window — need official backfill | master-data | partial — backfill needed |
| N9 | Tier B cross-source research-grade validation — **done + verified**: 35,390 Tier B rows, integrity test asserts every B row sits on an exact-agreement key (`test_tier_b_official_resolution.py`) | master-data | done |
| N10 | Status/next-phase doc refresh + commit batch | both | pending |
