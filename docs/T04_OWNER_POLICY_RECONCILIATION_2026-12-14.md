# T04 owner-policy reconciliation — 2026-12-14

This is an additive, restricted owner-decision reconciliation. It does not recollect floorsheets, compare providers, grant certification, admit records, merge a canonical generation, or deploy production.

## Exact population

| Disposition | Records |
|---|---:|
| Owner-approved final turnover | 590 |
| Owner-selected Chukul, no further verification requested | 1,044 |
| Unresolved; existing values retained | 3,319 |
| Prior dispositions preserved | 14 |
| **Total** | **4,967** |

The previous broad label “4,363 unresolved” is stale. It represented the combined residual cohort of 1,044 owner-selected Chukul records plus 3,319 unresolved records. The current owner-policy register separates them.

## November 29, 2023 specific approval

The 18 approved keys are already contained in the 1,044 Chukul owner-selected keys. All 18 selected amounts exactly match the existing Chukul overlay and the owner-policy register's effective turnover. They are not additional rows and must not be inserted a second time.

The new owner approval updates the decision provenance for these 18 keys and supersedes the predecessor final-turnover file's selected values:

- Chukul selected total: NPR 82,215,918.70
- Superseded predecessor total: NPR 84,739,882.60
- Difference: NPR 2,523,963.90

The original predecessor file is preserved and hash-pinned in the source manifest. The new approval file carries the owner decision and per-symbol Chukul transaction-count/volume summary.

## Required treatment

- Keep the 590 corrections as the existing restricted owner-approved cohort.
- Keep the 1,044 Chukul-selected values in a distinct owner-selected cohort; do not mislabel them as independently certified.
- Keep the 18 November 29 approvals as a subset/provenance update, not an extra population.
- Preserve all 3,319 unresolved records and all 14 prior dispositions, including CYCL.
- Preserve independently_certified=false and admitted=false for all 4,967 identities.
- Do not treat the legacy floorsheet_source field in the policy register as the owner-selected source for the 1,044 cohort. The explicit owner-selected overlay is the selection authority. The generated reconciled register adds selected_turnover_source=Chukul without overwriting historical evidence fields.
- No raw Chukul source-byte SHA-256 is asserted by this package. The 18-row owner evidence summary is not a substitute for original source bytes.

## Acceptance boundary

The new workflow checks exact composite-key joins, Decimal amount equality, population counts, superseded values, prior-decision protection, and zero certification/admission. It produces a derived owner_policy_reconciled_4967.csv plus summary and report as a hosted artifact.

**This is not independent certification.** Independent certification, canonical successor promotion, and production release remain separate gates. Production HOLD; AI/BUY DISABLED; canonical admissions 0; $0 additional spend.
