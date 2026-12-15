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

On December 15 the committed 18-row approval CSV failed its original-source SHA-256 check. The prior Git commit `643095ed5eaf4da1bfe1c9a710440f00dec3a303` preserves the corrupted copy. Reconstructing three transcription differences (CSSH to SSHL for security ID 2907, EPPER to UPPER for security ID 2792, and the SJCL Zeuton evidence-text amount from 8731087.0 to 878127.0) exactly reproduced the existing pinned original digest:

`6b31dcc210867d9bcdea3c5c4a4e7bc1f7e6d973807add815e381fbfd18056f4` (6,507 bytes, CRLF, final newline).

The original hash was not replaced. All selected turnover amounts, predecessor amounts, volumes and transaction counts are unchanged. This is recovery of the originally pinned byte representation, not a new owner decision. The existing effective-dated security master at `49b9e8bf41611386372569fa4f5df5d51050f506`, file `evidence/g12_effective_dated_security_master_2026-12-04.csv`, supports SSHL/2907 (listed 2020-10-22) and UPPER/2792 (listed 2019-01-11). No alias fallback is used by the verifier.

All 18 approvals are exact composite-key matches to the existing 1,044-record owner-selected cohort. Selected total NPR 82,215,918.70; predecessor total NPR 84,739,882.60; difference NPR 2,523,963.90. No additional policy identities, no remaining held symbol mismatch in the restored approval, and no change to technical certification or admission. The verifier hashes the exact byte payload before parsing it, rejects a redefined original approval digest, and rejects non-exact joins. File-specific Git attributes prevent newline conversion.

The later owner-closure package described on PR #116 remains unavailable in this checkout. Its 4,967 selections and 142 numerical discrepancies are not integrated by this correction; 3,319 unresolved dispositions in the committed policy register remain unchanged.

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
