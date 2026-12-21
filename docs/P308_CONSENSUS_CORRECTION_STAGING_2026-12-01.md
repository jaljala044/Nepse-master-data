# P308 — Consensus correction staging + admission requests

Stamp: `2026-12-01` · Branch: `p308/consensus-correction-staging`
Research-only. `admitted_records=0`, `production_activation=false`.

## Inputs (joined exactly by gap_id + field)

| Package | Commit | SHA-256 (csv) |
|---|---|---|
| P266 gap inventory | `dd0dadf…` | `cdcec98e…` |
| P272 ledger (PR #26) | `af4a7fdd…` | `9bf3236c…` |
| P301 ledger (PR #25) | `48061409…` | `da7e1697…` |
| P306 consensus package (PR #29) | `c6442261…` | `04ee582a…` |
| P307 reconciliation/audit (PR #30) | this stack | see evidence JSON |
| P286 chronology / P248 CA / P217 identity | — | recorded per-row |

P306's two evidence files vendored byte-identical (same filenames →
merge-safe). All prior evidence preserved unmodified.

## Scope

- **In scope**: the 14 P307 `SECONDARY_CONSENSUS_REVIEW` gap candidates →
  exactly their 16 P306 field rows (10 volume-only gaps, 2 low-only, 2
  mixed low|volume / high|volume).
- **Out of scope (not repeated)**: P306's remaining 111 field-level
  consensus rows on 55 chronology-held gaps — those gaps retain
  `CHRONOLOGY_UNRESOLVED` and are not record candidates.

## Verification performed per field (deterministic)

1. Order-independence (no open/close staged).
2. `original_recon_value` == recon value in P306 detail string.
3. `proposed_consensus_value` == a two-source agreement spanning distinct
   lineages (`floorsheet_tape` / `chukul_nepse_api` / `sharesansar`).
4. P307 audit `audit_passed=True` and P307 field values == P306 detail.
5. Symbol present in P217 identity master; `security_id` carried from P272.
6. Control row `price_basis=raw`, tier `A_VERIFIED_PENDING_RELEASE`.
7. P248 CA `NOT_READY` → price-field proposals flagged
   `RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED` (raw value supported; adjustment
   unresolved — reviewer decides). Volume fields unaffected by CA.

## Result — proposed / blocked / approved / admitted

| Status | Field rows | Gaps affected |
|---|---:|---:|
| PROPOSED_PENDING_REVIEW | **6** | 6 |
| BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS | **10** | 8 |
| approved | 0 | — |
| admitted | 0 | — |

**P306 package defect found**: for all 10 `SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN`
rows, P306's `proposed_consensus_value` holds the **dissenting control value**,
not the recon+srijan consensus value (e.g. BARUN 2015-11-03 volume: recon=620,
srijan=620 agree; control=560 dissenting; P306 proposed 560). P308 blocks these
rather than propagating the defect. Note the consensus actually *vindicates*
recon for those fields — the disputed record is the chukul control, a different
correction target requiring separate review.

## Admission requests

`evidence/p308_admission_requests_2026-12-01.{csv,json}` — 14 record-level
requests, all `PENDING_INDEPENDENT_REVIEW`, `approved_by` empty, each carrying:
proposed-record SHA-256, all input SHA-256s, control provenance_ref/tier,
identity flag, chronology/CA basis, required sign-offs
(`independent_reviewer+release_gate_owner`), and P306 rejection conditions.
`blocked_fields` annotates the 8 partially-staged requests.

Proposed records are research-tier: consensus fields carry
`SECONDARY_CONSENSUS_REVIEW` basis; non-conflicted fields carry control
single-source values flagged `CONTROL_SINGLE_SOURCE_RESEARCH`. No record is
canonical; open/close on these gaps were not conflicted and are carried from
the verified control pending the same review.

## Files

- `tools/p308_consensus_correction_staging.py` (`run`/`validate`)
- `evidence/p308_field_corrections_2026-12-01.{csv,json}` (16 rows)
- `evidence/p308_admission_requests_2026-12-01.{csv,json}` (14 rows)
- `evidence/p306_consensus_review_package_2026-12-01.{csv,json}` (vendored)
- `test_p308_consensus_correction_staging.py` (15 tests)
