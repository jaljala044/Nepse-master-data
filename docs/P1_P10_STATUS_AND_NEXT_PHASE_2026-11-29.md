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
`e627168`, coverage 2024-03-04+) + **272,941 Chukul historydata bars**
(pinned scanner ref `fa5f8361`, 281 payloads, 0 parse skips;
ShareSansar-covered dates deduplicated) reaching back before
2024-03-04 — **509,277 candidates total**. Evidence feeds: 200 lifecycle
intervals, 4,120 sessions, 1,329 exception quarantines, and the repeats
inventory **joined** (148,885-endpoint feed from pinned artifact
14985599288; both endpoints of every repeated pair quarantined).
`historical_evidence.prepare` indexes the feeds; 509k rows classify in
~4 min with identical fail-closed semantics (malformed inventory falls
back to the original scan).

| Set | Tier A | Tier B | Tier C | Tier D |
|---|---|---|---|---|
| exception_ledger (1,329) | 0 | 0 | 0 | **1,329** |
| sharesansar_history (235,007) | **82,041** | 0 | **38,030** | **114,936** |
| chukul_history (272,941) | **124,201** | 0 | **129,051** | **19,689** |

- Tier A records pass every per-record check; only inventory-scope
  acceptance and the independent release gate remain. `admitted` = 0.
- Tier C is dominated by `session_not_verified_open` and
  `lifecycle_missing_conflicting_or_ineligible` — dates outside the 200
  verified lifecycle intervals or on non-certified sessions (pre-listing
  dates, the 81 unverified equities, project-accepted sessions).
- Tier D is now dominated by `repeats_quarantine_match` (114,782
  ShareSansar rows) plus `invalid_ohlcv` (19,235 zero-volume/suspended
  bars), duplicate business keys (2,288), missing/invalid evidence
  (1,341) and exception-quarantine matches (1,144).
- Tier B is currently unpopulated: cross-source OHLC agreement exists
  only for exception keys, which are Tier D by geometry — correct, since
  ATO-anomaly candles need field-level resolution first.

Committed artifacts (`evidence/`): `admission_candidates_2026-11-29.csv`
(509,277 rows), `admission_source_{exception_ledger,sharesansar,chukul}_2026-11-29.csv`,
`admission_tier_assignments_2026-11-29.csv` (per-record tier + reasons),
`admission_tier_summary_2026-11-29.json` (pins + counts).
Reproduce: `tools/build_security_master.py --include-chukul
--repeat-candidates <artifact CSV>` then `tools/run_exception_admission.py`.

## Next phase

1. **P2 remainder**: work the 81 unverified equities — 22 triage buckets
   assigned (P116, NIMB resolved as ticker-reuse contamination pending
   upstream register fix); ADBL/AHPC/ALICL blocked pre-2012 archive
   boundary. Needs primary debut/commencement notices.
2. **Release-gate approval**: a human creates
   `evidence/release_gate_approval.json` for a tier report, then
   `tools/release_gate.py apply` emits the first admitted set (Tier A
   only). The committed tier report now binds the full 509,277-candidate
   run with the repeats feed joined; any release-gate request must bind
   that report (or a newer one). Until then admitted stays 0.
3. **Repeats inventory join**: **done** — pinned artifact
   `repeated-adjacent-ohlcv-candidates` (14985599288, ZIP SHA-256
   `4b8b7c27…`) joined as a 148,885-endpoint quarantine feed
   (`evidence/admission_evidence_repeats_2026-11-29.csv`); both endpoints
   of every repeated pair are quarantined conservatively.
   `unjoined_repeats_inventory=false`.
4. **Candidates expansion**: done for ShareSansar (all 281 symbols,
   2024+), Chukul historydata (all 281 symbols, pre-2024+), and the
   repeats feed. ShareHub LTP ruled out as candidates — see
   `docs/SHAREHUB_LTP_DERIVATION_RULE_2026-11-29.md` (LTP lacks OHLCV
   geometry; remains corroborating evidence only).
5. **ATO semantics gate**: **done (field-level pass)** —
   `tools/ato_field_resolution.py` applied `nepse_ato_semantics` to all
   1,329 exception keys → `evidence/ato_field_resolution_2026-11-29.csv`:
   1,288 `PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED`, 21 `REVIEW_REQUIRED`,
   20 `NONOPEN_OR_RANGE_CONFLICT`, 0 release_allowed. All keys need dated
   ATO execution evidence (floorsheet/broker) before field certification.
6. **P7–P9**: proceed in scanner/SMC/web repos against Tier B/C exports.
7. **Repeat-pair adjudication**: **done (review pass)** —
   `tools/repeat_pair_adjudication.py` over all 196,784 pairs →
   `evidence/repeat_pair_adjudication_2026-11-29.csv`: 31,269 suspect
   current-date non-session, 17,661 both-non-session, 147,452 calendar
   coverage gap, 32 suspect previous, 370 unresolved. Quarantine feeds
   unchanged; verdicts prioritize upstream row-level review.
8. **Acquisition survey**: `docs/HISTORICAL_ACQUISITION_SOURCES_2026-11-29.md`
   — floorsheet backfill via yonepse (665 sessions to 2026-11-27) and HF
   `urekmazino69` (603 floorsheet + **6,429 index days from 1997** —
   candidate evidence to extend verified sessions pre-2012); no public
   pre-2026-07-24 broker-summary archive found.
9. **P2 remainder**: per-symbol evidence package written —
   `docs/P2_UNVERIFIED_EVIDENCE_PACKAGE_2026-11-29.md` (80 symbols after
   SAIL resolved via P121; archive agreement, session status, triage
   bucket, required primary evidence). NIMB upstream register correction
   packaged — `docs/NIMB_REGISTER_CORRECTION_2026-11-29.md`.
10. **Session-calendar extension — evidence package complete**:
    `tools/session_calendar_extension.py` joined all 6,429 HF `indices/`
    files (1997-07-20 → 2026-08-26) against the pinned session feed →
    `evidence/session_calendar_extension_2026-11-29.csv` + doc
    `docs/SESSION_CALENDAR_EXTENSION_2026-11-29.md`. Results: 3,340
    MATCH_VERIFIED_OPEN, 236 PROJECT_ACCEPTED upgrade candidates,
    2,845 pre-2012 coverage dates (1997→2011), 8 post-2012 calendar gaps,
    0 conflicts vs VERIFIED_CLOSED. Review-only; calendar unchanged.
    **Next**: primary NEPSE evidence for the 8 gap dates (1 strong
    candidate 2016-09-04, 4 pre-2015 weekday, 3 Fri/Sat anomalies) and the
    236 upgrades (225 pre-2015 need primary, 11 post-2014 holiday-API
    cross-check) — see `docs/CALENDAR_GAP_AND_UPGRADE_ADJUDICATION_2026-11-29.md`.
    Consolidated candidate feed written —
    `evidence/session_calendar_hf_adjudication_candidates_2026-11-29.csv`
    (3,080 weekday candidates: 2,845 pre-2012 + 236 upgrades) + doc
    `docs/PRE2012_CALENDAR_EXTENSION_ADJUDICATION_CANDIDATES_2026-11-29.md`.
    **Next**: upstream adjudication/adoption of the 3,080 candidates, then a
    pre-2012 calendar-extension phase to unblock ADBL/AHPC/ALICL.
    Chukul corroboration done — `evidence/gap_upgrade_chukul_corroboration_2026-11-29.csv`
    (5/8 gaps multi-symbol corroborated incl. all 4 pre-2015 weekday +
    2016-09-04; 3 Fri/Sat anomalies unsupported; upgrades 2 corroborated,
    1 single-symbol review, 233 no Chukul coverage). Holiday-API
    cross-check: all 11 post-2014 upgrades are non-holidays
    (`evidence/post_2014_upgrade_holiday_crosscheck_2026-11-29.json`).
    **Floorsheet gaps filled** — HF floorsheet (603 days) joined vs
    calendar: zero conflicts, 9 VERIFIED_OPEN sessions lacked HF files;
    all 9 filled from `yonepse` floor_sheet/daily @ b7e7438
    (`evidence/hf_floorsheet_gap_fill_yonepse_2026-11-29.json`) plus the
    57-session tail 2026-08-27→2026-11-27
    (`evidence/floorsheet_tail_extension_yonepse_2026-11-29.json`).
    Coverage now continuous 2024-01-01→2026-11-27. Doc:
    `docs/CALENDAR_GAP_RESOLUTION_AND_FLOORSHEET_FILL_2026-11-29.md`.
