# P315 — Row-level reconciliation of the issue-#28 correction chain (2026-12-19)

Review-only reconciliation. `admitted_records=0`, production HOLD,
AI/BUY disabled, $0 expenditure. No canonical admission, no promotion of
pending candidates, no fabricated values.

## Chain reconciled

| Stage | Package | Records | Fields | Final statuses |
|---|---|---|---|---|
| P307 (PR #33) | `p307_admission_requests_batch_00..14` + corrected-records CSVs | 1,352 requests | 9,464 | 7,545 CORRECTED / 1,919 UNRESOLVED_SINGLE_SOURCE (preserved historical version) |
| P312 v2 | `p312_admission_requests_v2_batch_*` + `p312_corrected_records_v2_batch_*` | 1,352 | 9,464 | superseded by P313 |
| P313 (PR #40) | `p313_consolidated_requests_2026-12-01.json` | 1,352 | 9,464 | consolidated; Agent-6 adoption added |
| P314 | `p314_field_outcomes_2026-12-01.csv` | 1,352 | 9,464 | CORRECTED 7,543 · PENDING_DEPENDENCY 291 · UNRESOLVED 276 · OPTIONAL_UNAVAILABLE 1,352 · OPEN_WITHHELD 2 |
| P315 (this) | `p315_correction_reconciliation_2026-12-19.csv` | 1,352 | 9,464 | one row per (gap_id, field), single disposition each |

No double counting: P307 is the preserved upstream request set; P312→P313→
P314 is the single authoritative consolidated lineage (P313 manifest
`supersedes` records P307 as historical, P312-PR39 as superseded, and
P308/P309 as subsumed). Every (gap_id, field) appears exactly once in the
reconciliation output.

## Pipeline columns

`requested_action → p307_request_gap_id_match → p313_prior_status →
p314_final_status → dependency_state → evidence_checked →
correction_implemented → candidate_verification → recomputed_value →
missing_artifact → independent_approval → admission_decision`

- **CORRECTED (7,543)**: multi-source consensus values carried from the
  P314 request `corrected_fields`; `evidence_checked` names the supporting
  lineage groups. `independent_approval=NONE`, `admission_decision=
  NOT_ADMITTED` — consensus is evidence, not approval.
- **PENDING_DEPENDENCY (291 = 172 close + 119 turnover)**: Agent-6
  floorsheet-tape derivations. This run **independently re-derived all
  291** against sha256-pinned kaggle floorsheet bytes in
  `data/staging` (staging root
  `/Volumes/Untitled 2/NEPSE/Nepse-master-data/data/staging`):
  - 184 `VERIFIED_MATCH` (exact recompute),
  - 107 `VERIFIED_TOLERANCE_MATCH` (turnover candidates adopting the
    published value within the documented ≤0.05% rounding-noise
    tolerance; `match_kind=srijan=TOLERANCE`),
  - 0 mismatch / 0 hash mismatch / 0 missing source.
  Candidates remain **pending**: promotion requires an accepted
  dependency artifact binding the Agent-6 v1 package sha256 covering
  every named owner — none exists (`load_dependency_acceptances()` = 0).
- **UNRESOLVED (276)**: no ≥2 distinct lineage-group agreement; retained
  with exact reason.
- **OPTIONAL_UNAVAILABLE (1,352 txn_count)**: not in the canonical
  verified schema; explicitly unavailable, non-blocking.
- **OPEN_WITHHELD_CONTESTED_SEMANTICS (2)**: JSLBB/NGPL 2016-09-25 vendor
  open-carry; P314 T05 open-carry validation recorded CHECKED.

## Dependency trace (exact missing artifacts)

| Dependency state | Fields | Required owners | Producer artifact status |
|---|---|---|---|
| `HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS` | 172 close | agent7_chronology, agent4_price_basis | agent7: PR #36 `p316/p320-reconstruction-integrity` head `ea1fabce` — OPEN, 0 reviews, not consumed. agent4: **no artifact** — p301 `ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE`, p302 `ex_dates_extracted=0` |
| `HOLD_DEDUP_AND_ROUNDING_VALIDATION` | 119 turnover | agent5_dedup, agent4_price_basis | agent5: **no accepted dedup/rounding artifact** binds the Agent-6 v1 package sha256. agent4: same CA ex-date gap |

Every pending candidate also carries `ca_dependency=
AGENT4_PRICE_BASIS_REVIEW`; without CA ex-date evidence the price-basis
owner cannot accept, so all 291 remain blocked even if chronology/dedup
artifacts appear.

## Reproduce

```bash
python3 tools/p315_row_reconciliation.py   # writes CSV + manifest
python3 -m unittest test_p315_row_reconciliation -v
```

Staging root resolution order: `$P315_STAGING_ROOT`,
`<workspace>/Nepse-master-data/data/staging`, `<repo>/data/staging`.
Without a locatable root every candidate records `NOT_ATTEMPTED` —
fail-closed, never a fabricated match.

## Evidence hashes

Input SHA-256s (p314 field outcomes/requests, p313 field outcomes,
agent6 candidates, agent6 handoff) are recorded in
`evidence/p315_reconciliation_manifest_2026-12-19.json`; the manifest
itself is hashed in the PR comment. Output CSV sha256 is inside the
manifest.
