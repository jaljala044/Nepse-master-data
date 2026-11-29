# P1–P10 execution status and next phase — 2026-11-29

Assessment-memo priorities executed against this repository. Production
admission remains 0 everywhere; every artifact is research-classified.

| # | Task | Status | Evidence |
|---|---|---|---|
| P1 | Evidence-based record-level admission replaces blanket HOLD | **Done** | `master_admission.assign_tier` (A/B/C/D), `docs/TIERED_ADMISSION_2026-11-29.md` |
| P2 | Verify 281 equities individually | **In progress — 200/281 verified** | PR #469 baseline pinned `8a15052d`; `lifecycle_baseline.py` validates 0 errors; 81 remain `unverified` (sweep: 22 review candidates triaged in P116, 0 promotions) |
| P3 | Consolidated security identity & lifecycle master | **Done (v1)** | `evidence/security_identity_lifecycle_master_2026-11-29.csv` — 281 rows: security_id, symbol, ISIN, listing/trading dates, lifecycle interval, evidence status, first-trade date, event counts; built by `tools/build_security_master.py` |
| P4 | Isolate HRL conflict | **Done — decision APPROVED** | `docs/P115_HRL_2026-11-19_DECISION_PACKAGE_2026-11-29.md` — low=480.00 certified (483.90 was a close-value misassignment); approval recorded 2026-11-29 |
| P5 | Certify historical sessions individually | **Done (baseline)** | 4,120-session calendar validated: 3,390 verified_open, 2 verified_exceptional_open (2020-05-12/13 COVID), 490 verified_closed, 237 project_accepted_open, 1 exceptional_closed |
| P6 | Admit qualifying records for controlled research | **Done (dry-run, expanded)** | `tools/run_exception_admission.py` over **509,277 candidates** (ShareSansar 235,007 + Chukul 272,941 + 1,329 exceptions): **230,543 Tier A** pending release, **257,565 Tier C**, **21,169 Tier D**; `admitted=0`. Committed evidence/ run remains the 236,336-record ShareSansar-only report |
| P7 | Validate IDPAT V3.0 | External — scanner repo | Not actionable here |
| P8 | Validate SMC and ICT engines | External — scanner/SMC repos | Not actionable here |
| P9 | Scanner, web and app integration | External — downstream repos | Unblocked for Tier B/C data; production feeds still gated |
| P10 | Independent production acceptance | **Mechanism built, awaiting first approval** | `tools/release_gate.py` (P118): request binds tier report by sha256; admission requires human-signed `release_gate_approval.json`. Request regenerated for the 236,336-record report; `apply` correctly fails closed with admitted=0 |

## P6 detail — full-universe tier distribution

Committed run (`evidence/`): 1,329 exception-ledger keys + **235,007
ShareSansar history bars across all 281 register symbols** (pinned ref
`e627168`, coverage 2024-03-04+). Staging run
(`data/staging/admission_chukul/`, untracked): adds **272,941 Chukul
historydata bars** (pinned scanner ref `8a15052d`, 281 payloads, 0 parse
skips; ShareSansar-covered dates deduplicated) reaching back before
2024-03-04. Both runs share the same evidence feeds: 200 lifecycle
intervals, 4,120 sessions, 1,329 exception quarantines, repeats
inventory **not joined** (196,784-pair upstream artifact absent — absence
of match is not clearance). `historical_evidence.prepare` indexes the
feeds; 509k rows classify in ~4 min with identical fail-closed semantics
(malformed inventory falls back to the original scan).

| Set | Tier A | Tier B | Tier C | Tier D |
|---|---|---|---|---|
| exception_ledger (1,329) | 0 | 0 | 0 | **1,329** |
| sharesansar_history (235,007) | **106,342** | 0 | **128,511** | 154 |
| chukul_history (272,941) | **124,201** | 0 | **129,054** | 19,686 |

- Tier A records pass every per-record check; only inventory-scope
  acceptance and the independent release gate remain. `admitted` = 0.
- Tier C is dominated by `session_not_verified_open` and
  `lifecycle_missing_conflicting_or_ineligible` — dates outside the 200
  verified lifecycle intervals or on non-certified sessions (pre-listing
  dates, the 81 unverified equities, project-accepted sessions).
- Tier D: 80,212 `session_not_verified_open`, 19,235 `invalid_ohlcv`
  (zero-volume/suspended bars), 2,288 duplicate business keys, 1,341
  missing/invalid evidence, 1,144 exception-quarantine matches.
- Tier B is currently unpopulated: cross-source OHLC agreement exists
  only for exception keys, which are Tier D by geometry — correct, since
  ATO-anomaly candles need field-level resolution first.

Committed artifacts (`evidence/`): `admission_candidates_2026-11-29.csv`
(236,336 rows), `admission_source_{exception_ledger,sharesansar}_2026-11-29.csv`,
`admission_tier_assignments_2026-11-29.csv` (per-record tier + reasons),
`admission_tier_summary_2026-11-29.json` (pins + counts). Staging
artifacts (untracked, 509k rows): same filenames under
`data/staging/admission_chukul/`. Reproduce: `tools/build_security_master.py
[--out-dir DIR] [--include-chukul]` then `tools/run_exception_admission.py
--out-dir DIR`.

## Next phase

1. **P2 remainder**: work the 81 unverified equities — 22 triage buckets
   assigned (P116, NIMB resolved as ticker-reuse contamination pending
   upstream register fix); ADBL/AHPC/ALICL blocked pre-2012 archive
   boundary. Needs primary debut/commencement notices.
2. **Release-gate approval**: a human creates
   `evidence/release_gate_approval.json` for a tier report, then
   `tools/release_gate.py apply` emits the first admitted set (Tier A
   only). The committed request still binds the 236,336-record report;
   regenerate against the 509k staging report before requesting approval
   on the expanded set. Until then admitted stays 0.
3. **Repeats inventory join**: pull the 196,784-pair artifact into a
   pinned evidence feed so `repeats_quarantine_match` can fire.
4. **Candidates expansion**: done for ShareSansar (all 281 symbols,
   2024+) and Chukul historydata (all 281 symbols, pre-2024+ — staging
   run above). Remaining: ShareHub LTP archives are upstream-pinned but
   LTP-only rows lack OHLC geometry, so they cannot form candidates
   without a documented derivation rule.
5. **ATO semantics gate**: exception keys stay Tier D partly because
   open-outside-range needs the ATO fallback classifier
   (`nepse_ato_semantics.py`) wired into admission as a *field-level*
   resolution path, never whole-candle promotion.
6. **P7–P9**: proceed in scanner/SMC/web repos against Tier B/C exports.
