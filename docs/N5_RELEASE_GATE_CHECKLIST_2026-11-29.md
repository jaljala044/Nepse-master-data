# N5 — Release-gate approval checklist (specification, not approval)

Date: 2026-11-29
Gate: `tools/release_gate.py` — fail-closed; this document specifies what
a valid approval must contain. Creating the artifact is a human act.

## Current request

`evidence/release_gate_request_2026-11-29.json`
- tier_report: `evidence/exception_admission_tiers_2026-11-29.json`
- tier_report_sha256: `50058b0a…` (509,277 candidates)
- bound assignment CSVs: exception_ledger / sharesansar / chukul
- admissible tier: `A_VERIFIED_PENDING_RELEASE` (212,943 rows)

## Approval artifact spec — `evidence/release_gate_approval.json`

```json
{
  "kind": "release_gate_approval",
  "request_sha256": "<tier_report_sha256 from request>",
  "decision": "APPROVED",
  "reviewer": "<name/role of independent reviewer>",
  "decided_at": "<ISO-8601 with timezone, not future>",
  "rationale": "<what was reviewed and why it is accepted>"
}
```

Validation (`verify_approval`) rejects on: wrong kind, decision !=
APPROVED, request_sha256 mismatch, missing/blank reviewer, invalid or
future decided_at, missing rationale.

## Reviewer checklist before signing

- [ ] Tier report regenerated at the intended baseline head
- [ ] Spot-check Tier A rows against source extracts
      (`admission_source_*.csv`, `source_record` indexing)
- [ ] Confirm repeats feed joined (`unjoined_repeats_inventory=false`)
- [ ] Confirm 947 cross-source conflicts quarantined
      (`cross_source_agreement_2026-11-29.csv`)
- [ ] Lifecycle baseline validates clean at pinned head
- [ ] HRL decision (P115) and NIMB correction acknowledged
- [ ] Scope decision: approve all Tier A, or restrict via a filtered
      assignment CSV (gate admits tier-A keys present in bound files)

## After approval

`python3 tools/release_gate.py apply --root . --stamp <date>` emits
`evidence/release_admission_<date>.json` with the admitted key list.
Tier B/C/D remain non-admitted regardless.
