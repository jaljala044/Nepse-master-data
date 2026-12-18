# P117 — Exception admission tier audit and review package

Date: 2026-11-29
Tool: `tools/run_exception_admission.py --stamp 2026-11-29`
(→ `evidence/exception_admission_tiers_2026-11-29.json`)
Classification engine: `master_admission.evaluate` over the derived
exception candidates, PR #469 baseline evidence feeds, and the
three-source consensus matrix (539 cross-source keys).

## Result

9,795 candidate records reviewed. **admitted = 0** — every record
remains `HOLD`; tiers govern research use only.

| Tier | Count | Meaning |
|---|---|---|
| A_VERIFIED_PENDING_RELEASE | 4,942 | All machine-checkable evidence gates pass; waiting only on the independent release gate |
| C_PARTIALLY_VERIFIED_DEVELOPMENT | 3,509 | Partial evidence (e.g., open-field divergence or single-source coverage) |
| D_QUARANTINED | 1,344 | Missing/invalid evidence or unresolved conflicts (incl. the exception ledger remainder) |

Every record carries `independent_release_gate_not_implemented` in its
reasons — the sole structural blocker between tier A and admission.

## Review package contents (this commit)

- `evidence/exception_admission_tiers_2026-11-29.json` — per-record tier + reasons
- `evidence/admission_candidates_2026-11-29.csv`, `admission_evidence_*`,
  `exception_admission_sources_2026-11-29.json` — regenerated inputs
- `evidence/admission_source_exception_ledger_2026-11-29.csv`,
  `admission_source_sharesansar_2026-11-29.csv` — source extracts
- `docs/P115_HRL_2026-11-19_DECISION_PACKAGE_2026-11-29.md` — HRL field
  decision memo awaiting human signoff
- `docs/P116_LIFECYCLE_REVIEW_CANDIDATE_TRIAGE_2026-11-29.md` +
  `evidence/p116_review_candidate_triage_2026-11-29.json` — 22-symbol
  lifecycle triage; NIMB archive inconsistency flagged upstream

## What independent review must still do

1. Sign off the HRL 2026-11-19 field decision (P115).
2. Resolve the NIMB Chukul-vs-register inconsistency upstream.
3. Obtain primary lifecycle notices for the 17 long-dormancy symbols
   and rule on the 3 pre-2012 candidates (ADBL/AHPC/ALICL).
4. Implement/execute the independent release gate — until then
   `admitted_records` stays 0 by design.
