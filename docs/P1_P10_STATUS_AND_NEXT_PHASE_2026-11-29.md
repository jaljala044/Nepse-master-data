# P1–P10 execution status and next phase — 2026-11-29

Assessment-memo priorities executed against this repository. Production
admission remains 0 everywhere; every artifact is research-classified.

| # | Task | Status | Evidence |
|---|---|---|---|
| P1 | Evidence-based record-level admission replaces blanket HOLD | **Done** | `master_admission.assign_tier` (A/B/C/D), `docs/TIERED_ADMISSION_2026-11-29.md` |
| P2 | Verify 281 equities individually | **In progress — 200/281 verified** | PR #469 baseline pinned `8a15052d`; `lifecycle_baseline.py` validates 0 errors; 81 remain `unverified` (sweep: 22 review candidates triaged in P116, 0 promotions) |
| P3 | Consolidated security identity & lifecycle master | **Done (v1)** | `evidence/security_identity_lifecycle_master_2026-11-29.csv` — 281 rows: security_id, symbol, ISIN, listing/trading dates, lifecycle interval, evidence status, first-trade date, event counts; built by `tools/build_security_master.py` |
| P4 | Isolate HRL conflict | **Done pending human signoff** | `docs/P115_HRL_2026-11-19_DECISION_PACKAGE_2026-11-29.md` — four-source resolution: low=480.00 confirmed, 483.90 was a close-value misassignment; canonical row awaits decision |
| P5 | Certify historical sessions individually | **Done (baseline)** | 4,120-session calendar validated: 3,390 verified_open, 2 verified_exceptional_open (2020-05-12/13 COVID), 490 verified_closed, 237 project_accepted_open, 1 exceptional_closed |
| P6 | Admit qualifying records for controlled research | **Done (dry-run)** | `tools/run_exception_admission.py` over 9,795 candidates: **4,942 Tier A** pending release, **3,509 Tier C**, **1,344 Tier D**; `admitted=0` |
| P7 | Validate IDPAT V3.0 | External — scanner repo | Not actionable here |
| P8 | Validate SMC and ICT engines | External — scanner/SMC repos | Not actionable here |
| P9 | Scanner, web and app integration | External — downstream repos | Unblocked for Tier B/C data; production feeds still gated |
| P10 | Independent production acceptance | Procedural | Requires human signoff (P115 is the first queued decision) |

## P6 detail — first real tier distribution

Candidates: 1,329 exception-ledger keys + 8,466 ShareSansar history bars
(9 symbols, 2024-03+). Evidence feeds derived from the validated baseline:
200 lifecycle intervals, 4,120 sessions, 1,329 exception quarantines,
repeats inventory **not joined** (196,784-pair upstream artifact absent —
absence of match is not clearance).

- `exception_ledger`: 1,329/1,329 → **D_QUARANTINED** (no volume field in
  ledger; all keys geometry-flagged by definition).
- `sharesansar_history`: 4,942 → **A_VERIFIED_PENDING_RELEASE** (all
  per-record checks pass; only inventory-scope acceptance + independent
  release remain), 3,509 → **C** (2,892 unverified sessions — mostly
  project-accepted-open dates — and 937 lifecycle gaps), 15 → **D**
  (11 exception keys + 22 duplicate-key rows collapsing into 15 records
  plus invalid geometry).

## Next phase

1. **P2 remainder**: work the 81 unverified equities — 22 triage buckets
   assigned (P116); ADBL/AHPC/ALICL blocked pre-2012 archive boundary.
   Needs primary debut/commencement notices or upstream register fixes
   (GBIME, SANIMA predate listingDate; NIMB archive inconsistency).
2. **P115 signoff**: record the HRL 2026-11-19 decision to unblock the
   field-level quarantine.
3. **Repeats inventory join**: pull the 196,784-pair artifact into a
   pinned evidence feed so `repeats_quarantine_match` can fire.
4. **Candidates expansion**: ShareHub LTP/Chukul archives cover more
   symbols/dates than ShareSansar staging — extend `admission_candidates`
   generation to grow the Tier A/B research pool.
5. **ATO semantics gate**: exception keys stay Tier D partly because
   open-outside-range needs the ATO fallback classifier
   (`nepse_ato_semantics.py`) wired into admission as a *field-level*
   resolution path, never whole-candle promotion.
6. **P7–P9**: proceed in scanner/SMC/web repos against Tier B/C exports.
