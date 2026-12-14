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

## Owner policy source and committed projection hashes

The original Library file `NEPSE_turnover_successor_owner_policy.csv` was materialized and its raw bytes independently hashed: **70fc7a783212078c2d580a49960138c1863832e2c45ad31822fb1e5980452e95** (3,336,982 bytes; 4,967 data rows; 23 columns).

The GitHub evidence file `owner_policy_register_4967.csv` is a 22-column projection that omits the original source `index` column. Its committed bytes have a separate SHA-256 pin: **0fd29cd91b46f0097b79ede27e31c0c5b57998f224e1870f7ca20ab34ed71612**. The manifest preserves both hashes and describes the projection. CI verifies the committed projection hash and preserves the original-source hash claim; it does not claim that the projection bytes equal the original file bytes.

## November 29, 2023 specific approval

The immutable 18-row owner approval file contains 16 exact composite-key matches to the 1,044 Chukul owner-selected keys and two symbol-label mismatches: CSSH versus SSHL for security ID 2907, and EPPER versus UPPER for security ID 2792. For both exceptions, security ID + date uniquely locates the corresponding policy and Chukul overlay rows and the selected amounts match, but the verifier does not rewrite the owner source or apply those two approvals as exact-key provenance. They remain held pending an authoritative symbol-identity correction.

The 16 exact-key approvals update decision provenance and supersede their predecessor values. The two held rows are excluded from that applied subtotal. The immutable source file still carries all 18 owner decisions and per-symbol transaction-count/volume summaries.

The verifier reports separate selected and predecessor totals for the 16 applied rows and the two held rows. The aggregate source-file totals are not represented as 18 successfully applied exact-key approvals.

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
