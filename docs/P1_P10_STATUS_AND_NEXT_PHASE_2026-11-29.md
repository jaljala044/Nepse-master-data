# P1–P10 execution status and next phase — 2026-11-29

Assessment-memo priorities executed against this repository. Production
admission remains 0 everywhere; every artifact is research-classified.

| # | Task | Status | Evidence |
|---|---|---|---|
| P1 | Evidence-based record-level admission replaces blanket HOLD | **Done** | `master_admission.assign_tier` (A/B/C/D), `docs/TIERED_ADMISSION_2026-11-29.md` |
| P2 | Verify 281 equities individually | **In progress — 204/281 verified** | PR #469 baseline pinned `d72003a`; `lifecycle_baseline.py` validates 0 errors; 77 remain `unverified` (sweep pending re-run at this pin — see test status) |
| P3 | Consolidated security identity & lifecycle master | **Done (v1)** | `evidence/security_identity_lifecycle_master_2026-11-29.csv` — 281 rows: security_id, symbol, ISIN, listing/trading dates, lifecycle interval, evidence status, first-trade date, event counts; built by `tools/build_security_master.py` |
| P4 | Isolate HRL conflict | **Done — decision APPROVED** | `docs/P115_HRL_2026-11-19_DECISION_PACKAGE_2026-11-29.md` — low=480.00 certified (483.90 was a close-value misassignment); approval recorded 2026-11-29 |
| P5 | Certify historical sessions individually | **Done (baseline, extended to 1997)** | 6,964-session calendar validated: 6,470 verified_open (incl. pre-2012 HF-index extension), 490 verified_closed, 2 verified_exceptional_open (2020-05-12/13 COVID), 1 exceptional_closed, 1 project_accepted_open |
| P6 | Admit qualifying records for controlled research | **Done (dry-run, full universe + Tier B live)** | `tools/run_exception_admission.py` over **509,277 candidates**: **212,943 Tier A**, **35,390 Tier B** (first populated — exact Chukul↔ShareSansar OHLC agreement on 154,630 overlap dates), **124,299 Tier C**, **136,645 Tier D** (incl. 947 cross-source conflicts quarantined); `admitted=0` |
| P7 | Validate IDPAT V3.0 | External — scanner repo | Not actionable here |
| P8 | Validate SMC and ICT engines | External — scanner/SMC repos | Not actionable here |
| P9 | Scanner, web and app integration | External — downstream repos | Unblocked for Tier B/C data; production feeds still gated |
| P10 | Independent production acceptance | **Mechanism built, awaiting first approval** | `tools/release_gate.py` (P118): request binds the aggregate tiers report + per-set assignment CSVs by sha256; admission requires human-signed `release_gate_approval.json`. Request regenerated for the 509,277-candidate report; `apply` correctly fails closed with admitted=0 |

## P6 detail — full-universe tier distribution

Committed run (`evidence/`): 1,329 exception-ledger keys + **235,007
ShareSansar history bars across all 281 register symbols** (pinned ref
`e627168`, coverage 2024-03-04+) + **272,941 Chukul historydata bars**
(pinned scanner ref `d72003a`, 281 payloads, 0 parse skips;
ShareSansar-covered dates deduplicated) reaching back before
2024-03-04 — **509,277 candidates total**. Evidence feeds derived from
the validated baseline at `d72003a`: **204 lifecycle intervals, 6,964
sessions (calendar extended to 1997-07-20 via the HF index archive),
1,329 exception quarantines, and the repeats inventory joined**
(148,885-endpoint feed from pinned artifact 14985599288; both endpoints
of every repeated pair quarantined). `historical_evidence.prepare`
indexes the feeds; 509k rows classify in ~4 min with identical
fail-closed semantics (malformed inventory falls back to the original
scan).

| Set | Tier A | Tier B | Tier C | Tier D |
|---|---|---|---|---|
| exception_ledger (1,329) | 0 | 0 | 0 | **1,329** |
| sharesansar_history (235,007) | **83,455** | **35,390** | **535** | **115,627** |
| chukul_history (272,941) | **129,488** | 0 | **123,764** | **19,689** |
| **total (509,277)** | **212,943** | **35,390** | **124,299** | **136,645** |

- Tier A records pass every per-record check; only inventory-scope
  acceptance and the independent release gate remain. `admitted` = 0.
- **Tier B is now populated**: `tools/cross_source_agreement.py` joined
  Chukul↔ShareSansar on all 155,577 overlapping (symbol,date) pairs —
  **154,630 exact four-field OHLC matches (99.4%)**, 947 mismatches.
  Exact-match keys feed `cross_source_keys` so corroborated rows that
  fail only scope/session/lifecycle checks classify B (controlled
  research). The 947 mismatches were joined into the exceptions
  quarantine feed — the surviving single-source row for each disputed
  date is Tier D. Chukul-only dates (pre-2024, no ShareSansar overlap)
  cannot reach B; they remain A/C/D on their own evidence.
- Tier C is dominated by `lifecycle_missing_conflicting_or_ineligible`
  (dates outside the 204 verified lifecycle intervals: pre-listing
  dates and the 77 unverified equities — mostly Chukul pre-2012 rows
  with no second source).
- Tier D is dominated by `repeats_quarantine_match` (~114.8k,
  essentially all ShareSansar), `session_not_verified_open`,
  `invalid_ohlcv` (19,235 zero-volume/suspended bars), duplicate
  business keys, missing/invalid evidence, exception-quarantine
  matches, and the 947 `exceptions_quarantine_match` source conflicts.
- Caveat: Chukul and ShareSansar are two independent commercial
  archives but may share NEPSE upstream errors; Tier B is research
  grade only, never production.

Committed artifacts (`evidence/`): candidates and per-record tier
detail are split per candidate set to stay under the host's 100 MB
file limit — `admission_candidates_{exception_ledger,sharesansar_history,
chukul_history}_2026-11-29.csv` (509,277 rows total),
`admission_source_{exception_ledger,sharesansar,chukul}_2026-11-29.csv`,
`admission_tier_assignments_{set}_2026-11-29.csv` (per-record tier +
reasons + price_basis), `exception_admission_tiers_2026-11-29.json`
(aggregate-only report; record detail lives in the assignment CSVs),
`admission_tier_summary_2026-11-29.json` (pins + counts). Reproduce:
`tools/build_security_master.py --include-chukul` then
`tools/run_exception_admission.py`.

## Next phase

1. **P2 remainder**: work the 77 unverified equities — 22 triage buckets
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

## Next-10 priorities (post-P1–P10)

Canonical backlog lives in `docs/NEXT_10_PRIORITY_TASKS_2026-11-29.md`
(repo-sequenced N1–N10) and `docs/P125_FULL_UNIVERSE_ADMISSION_AND_NEXT_PHASES_2026-11-29.md`
(phase backlog). In addition, this repo's immediate follow-ons:

- **N-A**: floorsheet-vs-exception-key join — **done**:
  `tools/floorsheet_exception_join.py` →
  `evidence/floorsheet_exception_join_2026-11-29.csv`. All 11 modern
  exception keys have trades in BOTH floorsheet captures (HF + samir,
  identical trade counts/volume); ledger high matches floorsheet max
  everywhere, but **10/11 ledger opens fall outside the floorsheet
  trade range** — consistent with ATO/auction opens that trade-print
  floorsheets cannot see. Open-field certification still needs
  auction/ATO execution evidence, not floorsheet prints.
- **N-B**: Chukul↔ShareSansar agreement — **done**: 154,630/155,577
  overlap dates exact-match (99.4%); wired into admission as Tier B
  cross-source keys; 947 mismatches quarantined via the exceptions
  feed (`--conflict-keys`).
- **N-C**: re-run the external lifecycle sweep at baseline `d72003a`
  (77 unverified) once the archive fetch pipeline is available —
  `test_pr469_external_sweep` stays red until then.

## Follow-on results — official field resolution (N8) + Tier B verification (N9)

- **N8**: `tools/nepse_official_field_resolution.py` joined all 1,329
  exception keys against the pinned NEPSE official `today-price` capture
  (window 2025-11-27→2026-11-27, per-file SHA-256 verified). All **11
  covered keys resolve identically**: `OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH`
  — the ledger open equals `previousDayClosePrice`, not `openPrice`,
  while high/low/close match the exchange exactly. The official
  openPrice (which includes the pre-open auction) is now pinned per key
  in `evidence/nepse_official_field_resolution_2026-11-29.csv`. The
  remaining 1,318 keys predate the capture window; resolving them needs
  an official today-price backfill (upstream capture task — the endpoint
  window starts 2025-11-27, so pre-2025 keys likely need the historical
  archives instead). No ledger row was modified; keys stay Tier D
  pending the ATO semantics gate and human review.
  **Systemic finding**: 1,284/1,329 ledger keys have
  `open_equals_previous_close=true` and 1,325 `open_outside_range=true`
  — the open-field anomaly is one systematic misassignment pattern
  (carried-forward previous close), not 1,329 independent defects. The
  11 official resolutions confirm the pattern exactly; the same
  `previous_observed_close` field already in the ledger is the
  correction candidate for field-level repair upstream.
- **N9**: Tier B integrity verified — `test_tier_b_official_resolution`
  asserts all 35,390 B rows sit on exact Chukul↔ShareSansar agreement
  keys and none come from the exception ledger.

## Follow-on results — cross-source conflict arbitration (post-N P6) + floorsheet reconciliation (P7)

- **Conflict arbitration**: `tools/conflict_official_resolution.py` →
  `evidence/conflict_official_resolution_2026-11-29.{csv,json}` resolves
  all **947** quarantined Chukul↔ShareSansar conflict keys:
  - 97 keys inside the official `today-price` capture window
    (2025-11-27→2026-11-27): **94 ShareSansar matches official,
    2 Chukul matches, 1 neither** (UPCL 2026-04-27 — official open
    378.1 vs both archives 378, close side favors ShareSansar).
  - 850 keys outside the window: arbitrated against pinned floorsheet
    days (`data/staging/hf_floorsheet/*.csv.gz` 2024-01→2026-08 +
    `yonepse_floorsheet_tail/*.json` tail, stockId→symbol via the
    pinned security classification). Per-symbol session extremes
    (first/max/min/last trade rate) scored field-by-field:
    **252 favor Chukul, 173 favor ShareSansar, 421 ties, 4 no
    floorsheet data**. Ties are expected — most conflicts differ in a
    single field, and floorsheet first/last are trade-order proxies,
    not official open/close.
  - Verdicts are review-only: all 947 keys remain Tier D quarantined;
    upstream should apply the favored correction per its own change
    control. Floorsheet coverage now reaches every conflict date.
- **Floorsheet↔Chukul reconciliation** (parallel stream,
  `tools/hf_floorsheet_ohlcv_reconciliation.py`, commit `8129f1c`):
  603 pinned HF floorsheet days (49.7M contracts, 2024-01-02→
  2026-08-26) joined to the Chukul extract on 9,670 overlapping
  symbol-days — high match 99.1%, volume match 100%, low match 83.4%
  with all misses `floorsheet_low < chukul_low` (odd-lot signature,
  consistent with odd-lot trades printing outside the regular-market
  low). No admissions changed.

## Follow-on results — conflict volume tie-break + odd-lot reconciliation

- **Volume tie-break (conflict arbitration, pass 3)**: source volumes
  were joined from the raw staged payloads (Chukul `vol[]` aligned to
  epoch-`t`; ShareSansar `vol` col) for all 947 conflict keys, plus
  floorsheet quantity per symbol-day. Result: **volume cannot break the
  OHLC ties** — on all 425 `FS_TIE` rows BOTH archives' volumes equal
  floorsheet quantity exactly (421) or neither does (4). The conflicts
  are purely price-field differences; resolving them needs official
  historical OHLC (same backfill as post-N P1). Official-window rows
  additionally show `volume_match=BOTH` on all 97 keys.
- **Floorsheet gap-fill**: the 4 `FS_NO_DATA` conflicts
  (ENL 2024-08-11, SMATA 2024-08-15, ULBSL/VLBS 2024-09-22) were HF
  missing-days now covered by `data/staging/yonepse_floorsheet_gaps/`
  JSONs — all 947 conflicts now carry an evidence verdict (0 no-data).
- **Odd-lot reconciliation** (`tools/odd_lot_low_reconciliation.py` →
  `evidence/odd_lot_low_reconciliation_2026-11-29.{csv,json}`): of the
  1,601 reconciliation rows with `floorsheet_low < chukul_low`,
  excluding contracts with qty < 10 reconciles **1,593 (99.5%)** exactly
  to the Chukul low. The floorsheet-vs-archive low misses are an
  odd-lot-print artifact, not archive error. **8 residual rows** remain
  genuinely anomalous (e.g. CKHL 2024-01-02 fs_low 320.83 vs chukul_low
  492.7 — likely a floorsheet outlier/bad print) and are listed in the
  CSV for upstream review.
- **Identity coverage**: all 281 equities in the pinned security
  classification carry both ISIN and listingDate — the identity-master
  gap is lifecycle *events* (suspensions/changes/delistings), not
  missing identifiers.
- **ATO repair proposal**: `docs/ATO_PREV_CLOSE_REPAIR_PROPOSAL_2026-11-29.md`
  specifies the field-level repair path for the systemic
  open=previousClose defect (11 keys repairable now from pinned
  official evidence; 1,318 await the same historical backfill as P1).

## Follow-on results — NEPSE official source dedup + reclassification

The `nepse_official` today-price source (78,565 candidates) initially
collided with archive rows on ~61k shared business keys: `evaluate()`
treats same `(security_id, date, basis)` across sources as conflicting
duplicates, so every overlap key — and therefore the official feed
itself — landed in Tier D (587,842 reviewed: A=175,323 / B=21,059 /
C=124,149 / D=267,311).

`tools/run_exception_admission.py` now supersedes archive rows on
official-covered keys (official = exchange's own data; exception-ledger
dispute rows always kept; superseded rows remain in the candidate CSVs
and their agreement evidence in `official_archive_agreement_*.csv`).
Regenerated classification — **526,348 reviewed** (61,494 superseded),
`admitted=0`:

| set | A | B | C | D |
|---|---|---|---|---|
| exception_ledger (1,329) | 0 | 0 | 0 | 1,329 |
| sharesansar_history | 46,220 | 21,059 | 535 | 106,234 |
| chukul_history | 129,103 | 0 | 123,614 | 19,689 |
| nepse_official | 37,699 | 14,192 | 319 | 26,355 |
| **total** | **213,022** | **35,251** | **124,468** | **153,607** |

- Tier D dropped 267,311 → 153,607; Tier A recovered to 213,022 and
  Tier B to 35,251 (21,059 archive + 14,192 official rows, all still on
  exact-agreement keys — `test_tier_b_official_resolution` passes).
- Official-feed Tier D is legitimate quarantine: 19,737
  lifecycle-ineligible, 17,071 outside the 281-equity snapshot
  (non-equity NEPSE securities), 11,770 repeats-inventory matches,
  479 invalid OHLCV.
- Release-gate request regenerated against the new report
  (`tier_report_sha256 77c16917…`); `apply` still fails closed.

## Follow-on results — official<->archive keys into Tier B + sweep worklist

- **Official<->archive agreement keys now feed Tier B**:
  `tools/official_archive_history_keys.py` emits 60,916 exact
  five-field agreement keys (`archive_all_ohlc_match`) from
  `official_archive_agreement_*.csv`; `cross_source_keys` accepts the
  new flag and `run_exception_admission` merges them. Regenerated
  classification: **Tier B 35,251 -> 35,400** (+149 official rows now
  cross-validated by independent archives; C 124,468 -> 124,319).
  A/D unchanged; `admitted=0`. Release-gate request rebound
  (`633979f6…`).
- **578 official-vs-archive diffs fully adjudicated** (parallel stream,
  `04c0216`): 571 are the same ATO open=prevClose carry confirmed
  against exchange prices; 7 isolated close-only diffs documented.
  Archive rows on diff keys stay superseded — official data wins.
- **Sweep-v2 promotion worklist**:
  `evidence/sweep_v2_promotion_candidates_2026-11-29.{csv,json}` — all
  77 unverified symbols classified; **13 MULTI_ARCHIVE_EXACT_AGREEMENT**
  candidates (ACLBSL, HLI, LSL, MLBBL, PMLI, PRIN, RIDI, SALICO, SGIC,
  SJLIC, SPIL, SRLI, UAIL) awaiting primary debut/commencement notices;
  64 partial-review.

## Follow-on result — ShareSansar phantom non-session bars quantified

`evidence/non_session_candidate_audit_2026-11-29.json` joins all
candidates against the session feed:

- **ShareSansar: 79,430 rows on non-VERIFIED_OPEN dates** — 55,338 on
  dates absent from the calendar (weekends) + 24,092 on
  VERIFIED_CLOSED NEPSE holidays. **All carry positive volume**; 42,971
  are consecutive identical OHLCV signatures (carried-forward bars).
  Sampled dates (2024-03-08/11/15/16) have no floorsheet files —
  exchange confirms no trading. Chukul shows only 735 non-verified
  rows (121 are legitimate VERIFIED_EXCEPTIONAL_OPEN COVID sessions);
  the official feed shows zero.
- All such rows are already Tier D via session evidence — no admission
  impact — but upstream should treat ShareSansar non-session dates as
  fabricated and exclude them at ingest rather than relying on
  downstream quarantine. This also explains part of the
  ShareSansar<->Chukul disagreement surface.

## Follow-on result — exception-ledger HLC corroboration vs historical floorsheet

`tools/exception_floorsheet_hlc_resolution.py` joins all 1,329
exception-ledger keys against the pinned historical floorsheet archive
(`data/staging/kaggle_floorsheet`, SHA-256 manifest, 2,678 sessions
2014-05-05..2026-04-29), deriving per-symbol extremes over all contracts
and over qty>=10 (odd-lot-adjusted):

| verdict | keys |
|---|---|
| HLC_ALL_MATCH (h+l+c all corroborated) | 106 |
| HLC_PARTIAL_MATCH | 742 |
| HLC_MISMATCH (no field corroborated) | 24 |
| SYMBOL_NO_TRADES (floorsheet exists, symbol absent) | 7 |
| NO_FLOORSHEET_FILE (mostly pre-2014-05) | 450 |

- 879/1,329 keys now carry transaction-level HLC evidence — the first
  field-level corroboration for the pre-2025 exception cohort that the
  official today-price window cannot reach. The open field remains
  unassessable (floorsheet tapes exclude auction prints); first-trade
  rate is recorded as `open_reference` only.
- 24 HLC_MISMATCH keys are genuine disputes needing upstream review
  (concentrated in AHPC 2019-2020 and SKBBL — possibly price-adjustment
  or symbol-reuse artifacts).
- 7 SYMBOL_NO_TRADES keys support the "not eligible to trade" reading
  for those ledger rows.
- Evidence: `evidence/exception_floorsheet_hlc_resolution_2026-11-29.{csv,json}`.
  Review-only; admitted=0.

## Follow-on results — exception-key field/volume breakdown + dispute concentration

- **HLC field patterns** (`exception_floorsheet_hlc_resolution` CSV):
  of 742 HLC_PARTIAL_MATCH keys, **701 match high+low but not close** —
  expected, since floorsheet last-trade rate is an order proxy, not the
  official close/settlement price. Effective corroboration is therefore
  ~807 keys (106 full + 701 h+l) for the range fields; close and open
  still need exchange/auction evidence.
- **Archive-vs-floorsheet volume check**
  (`evidence/exception_archive_volume_vs_floorsheet_2026-11-29.json`):
  on exception keys present in both an archive and the floorsheet tape,
  Chukul volume matches floorsheet quantity on **812/850 (95.5%)** and
  ShareSansar on 10/11 — volume is corroborated independently nearly
  everywhere.
- **Dispute concentration**: the 24 HLC_MISMATCH + 39 volume-mismatch
  keys collapse onto ~7 symbols — **AHPC, SKBBL, SPDL, MERO, API,
  HIDCL, CHL** — the same cluster as the FAIL-72 disputed set. The
  1,329-key exception ledger is dominated by a handful of systematically
  divergent symbols (likely corporate-action/adjustment or symbol-reuse
  artifacts), not diffuse noise. Upstream should review these symbols'
  entire histories rather than key-by-key.

## Follow-on result — three-way divergence classification of exception keys

`tools/exception_triple_source_divergence.py` joins ledger + archive
(Chukul/ShareSansar) + floorsheet extremes on all 1,329 exception keys
(high/low decisive; close-vs-tape-last advisory):

| verdict | keys | meaning |
|---|---|---|
| ALL_AGREE_HL | 794 | ledger + archive + floorsheet all agree on h/l — triple-corroborated |
| LEDGER_ARCHIVE_AGREE_HL | 283 | ledger + archive agree; no floorsheet coverage |
| FLOORSHEET_GAP_OR_ANOMALY | 40 | all three present; ledger+archive agree, floorsheet tape disagrees |
| ARCHIVE_DIVERGENCE | 11 | ledger + floorsheet agree; archive bar suspect |
| LEDGER_ANOMALY | 21 | archive + floorsheet agree; **ledger field corrupted** |
| ALL_DIFFER | 6 | no pairwise agreement — needs primary evidence |
| LEDGER_ONLY | 174 | single-source coverage only |

- **1,128/1,329 keys now have at least dual-source h/l agreement**; only
  201 keys (21 ledger-anomaly + 6 all-differ + 174 ledger-only) lack it.
- The 21 `LEDGER_ANOMALY` keys are the cleanest corruption candidates —
  two independent sources agree against the ledger (mostly the AHPC
  h/l-swapped geometry seen in the mismatch cluster).
- Evidence: `evidence/exception_triple_source_divergence_2026-11-29.{csv,json}`.
  Review-only; admitted=0.

## Milestone — human release gate APPLIED (2026-11-29 late)

- Reviewer Jaljala's APPROVED decision (preserved in scanner repo
  `evidence/tier_a_admission_approval.json` @ `ddefe73b`) was placed at
  `evidence/release_gate_approval.json` after hash-chain verification
  (`request_sha256` = sha256 of tier report = `40991066…`).
- `release_gate.py apply` → `evidence/release_admission_2026-11-29.json`:
  **213,051 Tier-A records admitted**; B/C/D remain non-admitted.
- Post-gate partition + resample refreshed: verified daily now 213,051
  rows (includes the 29 calendar-promoted keys); weekly 53,851 /
  monthly 13,272; zero invalid OHLC skipped.
- Caveat: any admission rerun changes the tier-report sha → approval
  must be re-issued. `master_admission.evaluate()` still reports
  `admitted=0` by design (pre-gate contract); the admission record is
  the release artifact.
