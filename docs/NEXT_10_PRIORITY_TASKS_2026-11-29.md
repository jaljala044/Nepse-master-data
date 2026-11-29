# Next 10 priority tasks — 2026-11-29

Sequenced after the session-calendar extension, gap/upgrade adjudication,
Chukul corroboration, and HF floorsheet staging. All items are review-only;
`admitted=0`, `canonical_promotion_allowed=false` until human release-gate
approval.

| # | Task | Repo | Status |
|---|---|---|---|
| 1 | Validate HF floorsheet staging (603 files, 2024-01→2026-08) | master-data | in progress |
| 2 | Floorsheet-vs-broker_summary/OHLCV reconciliation for covered dates (P7/P8 quantification) | master-data | pending |
| 3 | Equity-only repeat-pair matrix (join instrument type) | master-data | pending |
| 4 | Unverified-lifecycle (79) vs pre-2012 calendar candidate impact analysis | master-data | pending |
| 5 | Release-gate checklist/template (approval artifact spec, not approval) | master-data | pending |
| 6 | Scanner sync to head 13127481 + refresh identity/lifecycle/calendar reports (calendar now 6,964 rows) | scanner-pro | pending |
| 7 | P4 invalid-row remaining 8 symbols — retrieve 1,339-record ledger artifact or document blocker | scanner-pro | pending |
| 8 | Two-source gate validator (assert ≥2 independent sources per resolved disposition) | scanner-pro | pending |
| 9 | Gap-key per-stock join with lifecycle/calendar status (prioritize missing-date resolution) | scanner-pro | pending |
| 10 | Status/next-phase doc refresh + commit batch | both | pending |

External/human blockers unchanged: primary NEPSE evidence for pre-2015 gaps/upgrades
and 79 unverified lifecycle equities; human release-gate approval.
