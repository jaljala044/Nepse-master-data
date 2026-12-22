# P307 — OHLCV adjudication reconciliation (P272 × P301)

Stamp: `2026-12-01` · Branch: `p307/adjudication-reconciliation`
Research-only. `admitted_records=0`, `production_activation=false`.

## Pinned inputs

| Artifact | Commit / SHA-256 |
|---|---|
| P266 gap inventory | commit `dd0dadf56e6625c30e38b428ce724234d5de6e14` · csv `cdcec98eeff7…` |
| P272 ledger (PR #26) | commit `af4a7fdd5a19e5f71259f156eee74a0df8c1d735` · csv `9bf3236c37df…` |
| P301 ledger (PR #25) | commit `48061409078b19ec642aa162250af9f4c168f463` · csv `da7e1697d844…` |
| P286 chronology audit | `5081ab5fcf5af48e2491e93f4cef4f3a3cbc247d954e812d2890d2f07fb47d3c` |
| P248 CA readiness | `6c9c37ab1cc908eddd2cbaebf7a8ec91a65cbc59047b39294d4656ea22d2ae94` |

P301's two evidence files were vendored byte-identical into `evidence/`
(same filenames already used on its branch → merge-safe). P272 and P301
originals are unmodified; both remain at 1,352 rows.

## Coverage proof

- P266 `OHLCV_RECONCILIATION_CONFLICT` rows: **1,352**, all unique `P266-OHV-*` IDs.
- P272 ledger: 1,352 rows, exact same ID set (0 missing / 0 extra / 0 dup).
- P301 ledger: 1,352 rows, exact same ID set (0 missing / 0 extra / 0 dup).
- Validator re-checks set equality, disposition vocabulary, per-row
  `admitted_records=0`, audit-candidate set equality, and summary flags.

## Disposition reconciliation (cross-tab)

| P272 | P301 | n | Reconciled |
|---|---|---:|---|
| SOURCE_VALUE_DIFFERENCE | CHRONOLOGY_UNRESOLVED | 1,208 | CHRONOLOGY_UNRESOLVED |
| CLOSE_SEMANTICS_UNRESOLVED | EXTERNAL_EVIDENCE_UNAVAILABLE | 130 | CLOSE_SEMANTICS_UNRESOLVED |
| SOURCE_VALUE_DIFFERENCE | INDEPENDENT_SECONDARY_CONSENSUS | 4 | SECONDARY_CONSENSUS_REVIEW |
| VOLUME_OR_TURNOVER_CONFLICT | INDEPENDENT_SECONDARY_CONSENSUS | 10 | SECONDARY_CONSENSUS_REVIEW |

Every P272 `SOURCE_VALUE_DIFFERENCE`/`VOLUME_OR_TURNOVER_CONFLICT` row that
P301 held for chronology maps to `CHRONOLOGY_UNRESOLVED`: the value
difference is real (preserved per-field in `field_verdict_comparison`), but
recon open/close derive from contract order that P286 proved non-chronological
for kaggle 2015–2016 (`FILE_ORDER_ONLY`; only 129,600/593k symbol-dates
`VERIFIED_CHRONOLOGY` per P296 v3). P272's value-level verdicts remain recorded
as evidence; they cannot select a winner without verified execution chronology.

The two ledgers' 130 close-semantics rows agree on substance: unresolved
without an official close definition (P301 `EXTERNAL_EVIDENCE_UNAVAILABLE` ≡
P272 `CLOSE_SEMANTICS_UNRESOLVED`).

## Consensus-candidate audit (14 rows)

Each P301 `INDEPENDENT_SECONDARY_CONSENSUS` gap was re-adjudicated
independently (`p307_consensus_candidate_audit_2026-12-01.{csv,json}`):

- **Order independence**: all conflicting fields ∈ {high, low, volume,
  turnover} — no open/close anywhere (chronology cannot be inferred from
  volume/close agreement; verified per-field, not per-gap).
- **Field-level support recomputed** from p213 recon v2, verified chukul
  control and staged srijan rows — all 14 reproduce a two-source agreement.
- **Lineage independence**: agreeing pairs span distinct lineages
  (`floorsheet_tape` vs `chukul_nepse_api` vs `sharesansar`; P159 shows
  srijan≡zeuton byte-identical ShareSansar lineage, distinct from chukul on
  ~11.7% of common keys). No shared-lineage consensus found.
- **P272 cross-check**: P272's recorded recon/control/srijan values match
  recomputation for every audited field.
- **CA basis**: P248 `NOT_READY` recorded; consensus is raw-value agreement,
  no adjustment implied.
- **Identity**: `identity_master_present=True` for all 14.

Result: **14/14 PASS** → `SECONDARY_CONSENSUS_REVIEW`. This is the strongest
evidence tier available, but remains review-only — not admission, not official
verification.

## Reconciled dispositions (mutually exclusive)

| Disposition | n | Basis |
|---|---:|---|
| CHRONOLOGY_UNRESOLVED | 1,208 | ≥1 order-dependent field; recon ordering unsound (P286) |
| CLOSE_SEMANTICS_UNRESOLVED | 130 | `close_semantics_difference`; official close definition absent |
| SECONDARY_CONSENSUS_REVIEW | 14 | order-independent fields; two distinct lineages agree; audit PASS |
| CONSENSUS_AUDIT_FAILED / VOLUME_OR_TURNOVER_CONFLICT / SOURCE_VALUE_DIFFERENCE / EXTERNAL_EVIDENCE_UNAVAILABLE | 0 | reserved vocabulary; no row required them |

## Prioritized unresolved clusters

`chronology_clusters_by_symbol` / `by_month` in the JSON group the 1,208
chronology-held gaps — recovery priority is verified execution chronology for
kaggle 2015–2016 floorsheets (or an official daily summary defining open/close).
Close-semantics cluster needs NEPSE's official close definition.

## Files

- `tools/p307_ohlcv_adjudication_reconciliation.py` (`run` / `validate`)
- `evidence/p307_ohlcv_adjudication_reconciliation_2026-12-01.{csv,json}`
- `evidence/p307_consensus_candidate_audit_2026-12-01.{csv,json}`
- `evidence/p301_ohlcv_conflict_adjudication_2026-12-01.{csv,json}` (vendored inputs)
- `evidence/p286_chronology_audit.json` (vendored input)
- `test_p307_ohlcv_adjudication_reconciliation.py` (20 tests)
