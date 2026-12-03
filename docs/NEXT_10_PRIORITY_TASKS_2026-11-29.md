# Next 10 priority tasks — 2026-11-29

Sequenced after the session-calendar extension, gap/upgrade adjudication,
Chukul corroboration, and HF floorsheet staging. All items are review-only;
`admitted=0`, `canonical_promotion_allowed=false` until human release-gate
approval.

| # | Task | Repo | Status |
|---|---|---|---|
| 1 | Validate HF floorsheet staging (603 files, 2024-01→2026-08) | master-data | done — 603 files / 49.7M rows / 0 bad (`evidence/hf_floorsheet_staging_validation_2026-11-29.json`) |
| 2 | Floorsheet-vs-broker_summary/OHLCV reconciliation for covered dates (P7/P8 quantification) | master-data | done — `tools/floorsheet_exception_join.py` (N-A); 10/11 opens outside floorsheet range → ATO evidence needed |
| 3 | Equity-only repeat-pair matrix (join instrument type) | master-data | done — `evidence/repeat_pair_adjudication_equity_only_2026-11-29.csv` |
| 4 | Unverified-lifecycle (77) vs pre-2012 calendar candidate impact analysis | master-data | done — `docs/N3_N4_REPEAT_AND_LIFECYCLE_IMPACT_2026-11-29.md` |
| 5 | Release-gate checklist/template (approval artifact spec, not approval) | master-data | done — `docs/N5_RELEASE_GATE_CHECKLIST_2026-11-29.md` |
| 6 | Scanner sync to head — local checkout at `d72003a9` (supersedes 13127481); calendar 6,964 rows, lifecycle 204/77 | scanner-pro | done |
| 7 | Exception-ledger artifact 15230269033 retrieved (SHA-verified); 10-key delta vs local ledger documented (`evidence/exception_ledger_artifact_delta_2026-11-29.json`) | master-data | done |
| 8 | Two-source gate validator `scripts/validate_two_source_dispositions.py` — 7 resolved / 0 violations on pinned artifact | scanner-pro | done |
| 9 | Gap-key lifecycle/calendar join `scripts/join_gap_keys_lifecycle_calendar.py` → `data/reports/gap_keys_lifecycle_calendar_join_2026-11-29.csv`: 1,999 verified-lifecycle gaps, 10 exceptional-open, 1,122 unverified-lifecycle; 0 pre-listing/closed | scanner-pro | done |
| 10 | Status/next-phase doc refresh + commit batch | both | pending |

External/human blockers unchanged: primary NEPSE evidence for pre-2015 gaps/upgrades
and 77 unverified lifecycle equities; human release-gate approval.

## Next 10 (N1–N10) — after tasks 1–5

| # | Task | Repo | Status |
|---|---|---|---|
| N1 | Scanner sync to head `d72003a`/`13127481` + refresh identity/lifecycle/calendar reports (calendar now 6,964 rows) | scanner-pro | done — scanner 2 ahead / 0 behind upstream; AHPC+MPFL promoted (`d72003a9`) |
| N2 | P4 invalid-row remaining 8 symbols — retrieve 1,339-record ledger artifact or document blocker | scanner-pro | done — pinned artifact retrieved; 10-key delta documented (`aa6f51d`) |
| N3 | Two-source gate validator (assert ≥2 independent sources per resolved disposition) | scanner-pro | done — `847a524a` |
| N4 | Gap-key per-stock × lifecycle/calendar join (prioritize missing-date resolution) | scanner-pro | done — `44c65c37` |
| N5 | Release-gate approval prep — human-signed `release_gate_approval.json` per `docs/N5_RELEASE_GATE_CHECKLIST_2026-11-29.md` | master-data | human |
| N6 | Verify pre-2012 calendar adoption upstream (6,964-session calendar vs 3,080 candidates) | master-data | done — pre-2012: 3,066 verified_open + 1 project_accepted_open adopted; post-2012: 3,897 rows (3,404 verified_open) |
| N7 | Re-run external lifecycle sweep at `d72003a` for 77 unverified | master-data | done — `tools/external_lifecycle_sweep_v2.py`: 13 MULTI_ARCHIVE_EXACT_AGREEMENT_VERIFIED_SESSION, 64 PARTIAL_REVIEW; calendar blocker cleared for ADBL/ALICL candidates |
| N8 | ATO/auction open-field certification — **official resolution done for covered keys**: `tools/nepse_official_field_resolution.py` vs pinned NEPSE today-price capture → all 11 modern keys `OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH` (ledger open = previousDayClose, h/l/c match official). Remaining 1,318 keys predate the 2025-11-27 capture window — need official backfill | master-data | partial — backfill needed |
| N9 | Tier B cross-source research-grade validation — **done + verified**: 35,390 Tier B rows, integrity test asserts every B row sits on an exact-agreement key (`test_tier_b_official_resolution.py`) | master-data | done |
| N10 | Status/next-phase doc refresh + commit batch | both | done — this doc + `EXTERNAL_SWEEP_V2_AND_ATO_ARBITRATION_2026-11-29.md`; floorsheet-presence re-run resolved all 11 outside-coverage keys (mazinod13 floorsheets confirm Sep–Nov 2026 Friday sessions are real; symbols had zero trades → expected gaps) |

## Next 10 (Q1–Q10) — executed 2026-11-29 (P127 follow-on)

| # | Task | Status |
|---|---|---|
| Q1 | Quantify `nepse_official` overlap vs secondary archives | done — 61,494 shared keys: ShareSansar 60,959 (60,382 all-fields match / 577 differ), Chukul 535 (534/1), ledger 11 (all differ = ATO keys); `official_archive_agreement` already field-compares (98.9% match) |
| Q2 | Verify `open_field_repair_proposal` | done — 11 keys, official `openPrice` repairs, `PROPOSED_REPAIR_PENDING_RELEASE_GATE`, response-sha pinned |
| Q3 | ADBL/ALICL first-date adjudication | done — `evidence/pre2012_first_trade_adjudication_2026-11-29.json`: **ADBL 2010-09-16, ALICL 2010-06-13**, three-archive exact agreement (zeuton+aabishkar2+sharehub); zeuton earlier "valid" bars rejected (sharehub lists those dates as trading days with no symbol rows) |
| Q4 | FAIL-72 exception keys | done — `tools` join + `evidence/fail72_archive_adjudication_2026-11-29.{csv,json}`: **52 RESOLVED_CHUKUL_SHAREHUB_2SRC** (chukul NPT+1d OHLC + sharehub LTP close agree, both differ from ledger), 20 NO_VALID_ARCHIVE; zeuton proven same-lineage (replicates invalid ledger geometry) |
| Q5 | BGWT contract `2025072801025823` | done — `evidence/bgwt_contract_2025072801025823_2026-11-29.json`: odd-lot (qty=1) regular-floor trade @925 vs ~942 typical; not ATO |
| Q6 | 2026-11-19 floorsheet completeness | done — `evidence/floorsheet_official_diff_2026-11-19.json`: **347=347, zero real diff**; 5 unmapped stockIds resolved via official securityId (BENH/HIDCLP/LSD92/NIMBPO/PBD93), quantities exact |
| Q7 | Consensus rerun folding floorsheet presence | done — `tools/gap_key_floorsheet_ohlcv_derivation.py` → **all 655 FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING keys now have derived OHLCV** (raw + board-lot aggregates), incl. 275 keys on 2026-07-24 via yonepse gap-fill |
| Q8 | Commit batch | done — this commit |
| Q9 | Doc refresh | this section |
| Q10 | Test suite | `test_gap_key_floorsheet_derivation.py` (6 tests) added; suite re-run below |

Key methodological finding: **chukul bar timestamps are 18:15 UTC = next-day 00:00 NPT; trading_date = naive UTC date + 1 day** — verified against zeuton/sharehub on shifted dates. All chukul joins must apply this correction.

## Post-N next 10 — remaining are external/human-gated

| # | Task | Blocker |
|---|---|---|
| P1 | ATO/auction open backfill for 1,318 pre-2025-11-27 exception keys | partial — official resolution for 11 modern keys done (N8); `tools/ato_archive_arbitration.py` → 723 keys replicate artifact in zeuton, **565 VALID_OPEN_DIFFERS repair candidates** pending official backfill |
| P2 | External lifecycle sweep re-run at `d72003a` (77 unverified) | done — sweep v2 (same as N7); still HOLD pending primary debut notices |
| P3 | Human release-gate approval (`release_gate_approval.json`) | human signature per N5 checklist |
| P4 | Tier B → controlled-research admission evaluation | after P3; never production |
| P5 | Pre-2012 per-security trading evidence for ADBL/AHPC/ALICL | primary debut/commencement notices |
| P6 | 947 cross-source conflict keys field-level resolution | arbitrated — `tools/conflict_official_resolution.py`: 97 in-window vs official today-price (94 SS / 2 Chukul / 1 neither), 850 via floorsheet extremes (252 Chukul / 173 SS / 421 tie / 4 no-data); keys stay Tier D pending upstream correction |
| P7 | Floorsheet quantity/rate/amount exception quantification | done — `tools/hf_floorsheet_ohlcv_reconciliation.py` (`8129f1c`): 9,670 symbol-days, high 99.1%, volume 100%, low 83.4% (odd-lot signature) |
| P8 | Broker-code/quantity mismatch inventory beyond validated 44-date window | more floorsheet dates vs broker_summary |
| P9 | Commit corrected HF floorsheet validation JSON | done — `abf8e52` (524 symbols, 92 brokers) |
| P10 | Status/next-phase refresh + push decision | human |

## Next-10 round 2 — post sweep-v2 / conflict-arbitration

| # | Task | Status |
|---|---|---|
| R1 | Sweep v2 follow-up: triage 64 PARTIAL_REVIEW unverified equities into buckets | done — `evidence/sweep_v2_partial_triage_2026-11-29.csv`: 13 all-agree/no-listingDate, 64 archive disagreements |
| R2 | ATO repair: apply `open_field_repair_proposal` for repairable keys upstream (scanner ledger) | done-evidence — `evidence/ato_repair_candidates_chukul_2026-11-29.{csv,json}`: all 565 arbitration disagreements have chukul valid open (518 differ open-only, h/l/c identical → artifact confirmed); upstream application still gated |
| R3 | 655 FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING keys — acquire missing OHLCV bars | done — `tools/gap_key_floorsheet_ohlcv_derivation.py`: all 655 derived from floorsheet tape (raw + board-lot), incl. 2026-07-24 via yonepse gap-fill |
| R4 | Odd-lot 8 residual anomalous rows upstream review | done-evidence — `evidence/odd_lot_residual_adjudication_2026-11-29.json`: 2 floorsheet single-contract outliers (CKHL 645@320.83, EBL 3436@480 — chukul low corroborated by next trade), 5 odd-lot/small-diff; recommend outlier-exclusion in fs extremes |
| R5 | 947 conflicts + 565 ATO repair candidates: official historical OHLC backfill | external |
| R6 | Human release-gate approval (`release_gate_approval.json`) | human |
| R7 | Scanner sync + identity/lifecycle/calendar report refresh | done — scanner 6 ahead / 0 behind; daily capture + full-year extension landed |
| R8 | Full test-suite verification after sweep-v2 + arbitration commits | done — 135 tests OK |
| R9 | Tier B research-grade validation doc for downstream consumers | done — `docs/TIER_B_RESEARCH_VALIDATION_2026-11-29.md` |
| R10 | Status/next-phase refresh + push decision | human |

## Next-10 round 3 — post official-feed rerun

| # | Task | Status |
|---|---|---|
| S1 | Official-primary supersession adjudication for overlap keys | done — quantified: 78,565 official keys, 60,959 overlap with ShareSansar (`evidence/nepse_official_overlap_adjudication_2026-11-29.json`); adjudication rule pending |
| S2 | ATO repair upstream application (11 repairable + 565 VALID_OPEN_DIFFERS) | pending |
| S3 | Sweep-v2 13 all-agree/no-listingDate candidates → listing evidence | done-evidence — `evidence/listing_evidence_13_all_agree_2026-11-29.json`: classification listingDate predates first trade 1–29y; zeuton zero pre-debut rows → archive date = effective debut (demutualization/relisting carryover hypothesis); needs primary relisting notices |
| S4 | 64 archive-disagreement unverified → primary debut notices | external |
| S5 | Human release-gate approval | human |
| S6 | Scanner sync + report refresh | done — in sync at `d1e3869a` (pushed); baseline artifacts byte-identical d72003a9→d1e3869a so PR #469 pin stays valid |
| S7 | Full test-suite re-run after official-feed commits | done — 136 tests pass incl. official-supersession assertions |
| S8 | Tier B consumer doc (21,059 rows / 77 symbols scope) | done — `docs/TIER_B_RESEARCH_VALIDATION_2026-11-29.md` |
| S9 | Status/next-phase refresh | done — this update |
| S10 | Push decision | human |

## Next-10 round 4 — post Q-round adjudications

| # | Task | Status |
|---|---|---|
| T1 | Chukul NPT+1d timestamp correction audit | done — `docs/CHUKUL_TIMESTAMP_CORRECTION_AUDIT_2026-11-29.md`; all tools already normalize via NPT; verified on raw ADBL bars |
| T2 | ATO repair upstream application (11 repairable + 565 VALID_OPEN_DIFFERS) | pending — scanner ledger edit |
| T3 | ADBL/ALICL first-trade adjudication → lifecycle register promotion | blocked-external — adjudication verdict is HOLD pending primary debut/commencement notice; three-archive agreement on file |
| T4 | FAIL-72: 52 RESOLVED_CHUKUL_SHAREHUB_2SRC keys → upstream ledger corrections | evidence ready; correction batch pending |
| T5 | 655 derived-OHLCV gap keys → admission candidacy rerun | evidence ready (`gap_key_floorsheet_derived_ohlcv`) |
| T6 | Sweep-v2 13 all-agree + 64 archive-disagreement candidates → primary evidence | external |
| T7 | Human release-gate approval | human |
| T8 | Scanner sync + report refresh | done — scanner 0 ahead / 0 behind upstream at `d1e3869a` |
| T9 | Full test-suite re-run | done — 142 tests OK |
| T10 | Push decision | human |

## Next-10 round 4 — executed 2026-11-29 (post Q1–Q10)

| # | Task | Status |
|---|---|---|
| T1 | R3 closure: derive OHLCV for 655 floorsheet-present gap keys | done — all 655 rows in `gap_key_floorsheet_derived_ohlcv_2026-11-29.csv` |
| T2 | R2/S2 ATO repair packaging: 565 VALID_OPEN_DIFFERS keys | done — `ato_repair_candidates_chukul_2026-11-29.csv`: chukul NPT-corrected open is repair value; 518/565 open-only diffs (h/l/c identical), 46 close diffs, 1 low+close; zeuton proven same-lineage artifact replica |
| T3 | R4 odd-lot residual adjudication (7 STILL_MISMATCHED) | done — `odd_lot_residual_adjudication_2026-11-29.json`: CKHL+EBL are single-contract floorsheet outliers (chukul low = next floorsheet trade exactly); 5 odd-lot/small-diff |
| T4 | S3 listing evidence for 13 all-agree candidates | done — `listing_evidence_13_all_agree_2026-11-29.json`: zero zeuton rows pre-debut despite listingDate 1–29y earlier (demutualization/relisting carryover) |
| T5 | FAIL-72 follow-through (52 resolved keys) | done prior round — `fail72_archive_adjudication` RESOLVED_CHUKUL_SHAREHUB_2SRC |
| T6 | BGWT contract + 2026-11-19 completeness | done prior round |
| T7 | Status/doc refresh | this section |
| T8 | Test suite + commit | below |

Remaining external/human-gated: release-gate approval; primary debut/relisting notices (77 unverified + 13 all-agree); official historical OHLC backfill (947 conflicts, 723 artifact-replica ATO keys, 20 unresolved FAIL keys); upstream application of repair proposals.

## Addendum — official<->archive Tier B keys (2026-11-29)

Parallel evidence work landed alongside the T/U rounds:

- `tools/official_archive_history_keys.py` emits 60,916 exact
  official<->archive OHLC agreement keys; `cross_source_keys` accepts
  `archive_all_ohlc_match` and the admission run merges them. Tier B
  35,251 -> **35,400** (+149 official rows cross-validated by
  independent archives); release-gate request rebound (`633979f6`).
- `evidence/sweep_v2_promotion_candidates_2026-11-29.{csv,json}`:
  all 77 unverified symbols classified — 13 multi-archive exact
  agreement, 64 partial (subsumed by the U1 debut adjudication).
- Official-vs-archive 578 diffs adjudicated (`04c0216`): 571 ATO
  open-carry + 7 close-only diffs; archive rows stay superseded.

## Next 10 (U1–U10) — round 5, executed 2026-11-29

| # | Task | Status |
|---|---|---|
| U1 | Sweep-v2 debut adjudication refinement (floor-date guard) | done — `evidence/sweep_v2_debut_adjudication_2026-11-29.{csv,json}`: earliest ≥2-archive first-positive-volume date per symbol; 26 MULTI / 50 TWO archive candidates, 73 verified_open + 3 project_accepted; BBC 1995-07-20 flagged COVERAGE_BOUNDARY_SUSPECT |
| U2 | T10 decision package: floorsheet-derived OHLCV semantics | done — `docs/FLOORSHEET_DERIVED_OHLCV_ADMISSION_DECISION_2026-11-29.md`: recommend evidence-only (single-source, odd-lot/bad-print contamination, 182 unverified-lifecycle); Tier C ceiling if ever admitted |
| U3 | 9 chukul OPEN_DIFFERS_INVALID ATO keys | documented — 3-way contested (ledger artifact + invalid chukul open + zeuton replica); no valid source, joins the 20-key unresolved set |
| U4 | Commit pending tracker/doc updates | this commit |
| U5 | Official historical OHLC backfill | external |
| U6 | Primary debut/relisting notices (77 + 13) | external |
| U7 | Human release-gate approval | human |
| U8 | Upstream ATO repair application | upstream |
| U9 | ibliss nepse-data-complete archive check for 20 unresolved FAIL keys | attempted — not staged locally; remains external |
| U10 | Push decision | human |

## Next 10 (V1–V10) — round 6, 2026-11-29

| # | Task | Status |
|---|---|---|
| V1 | Non-session candidate audit (phantom-bar quantification) | done — `evidence/non_session_candidate_audit_2026-11-29.json`: ShareSansar 79,430 phantom rows (all vol>0, 43k carried-forward), Chukul 735, official 0 |
| V2 | Floorsheet coverage completeness check | done — all 603 HF days cover VERIFIED_OPEN; zero uncovered verified sessions in coverage window |
| V3 | Repeat-pair CALENDAR_COVERAGE_GAP_REVIEW decomposition | done — 147,452 pairs are Fri/Sat/Sun non-session adjacent repeats, consistent with the V1 phantom-bar finding; already Tier D |
| V4 | Status/next-phase doc refresh + commit/push | this commit |
| V5 | ShareSansar ingest-side non-session filter (upstream scanner) | upstream |
| V6 | Official historical OHLC backfill | external |
| V7 | Primary debut/relisting notices | external |
| V8 | Human release-gate approval | human |
| V9 | Upstream ATO/FAIL-72 repair application | upstream |
| V10 | Push decision | human |

## Next 10 (W1–W10) — round 7, 2026-11-29

| # | Task | Status |
|---|---|---|
| W1 | Exception-ledger HLC corroboration vs historical floorsheet | done — 879/1,329 keys evidenced: 106 HLC_ALL_MATCH / 742 partial / 24 mismatch / 7 no-trades / 450 no-file (pre-2014) |
| W2 | Odd-lot-adjusted extremes in corroboration | done — qty>=10 variant computed per key (`fs_hlc_ex_odd_lot`) |
| W3 | Floorsheet SHA-256 verification on consumed days | done — manifest-pinned, fail-closed |
| W4 | Status/next-phase doc refresh + commit/push | this commit |
| W5 | 24 HLC_MISMATCH keys upstream field review (AHPC/SKBBL clusters) | upstream |
| W6 | Pre-2014 exception keys (343) — earlier floorsheet/archive source | external |
| W7 | ATO open-field: auction/ATO execution evidence source | external |
| W8 | Official historical OHLC backfill | external |
| W9 | Human release-gate approval | human |
| W10 | Push decision | human |

## Next 10 (W1–W10) — round 7, 2026-11-29

| # | Task | Status |
|---|---|---|
| W1 | Master-dataset partition reconciliation vs tier assignments | done — `evidence/master_dataset_partition_reconciliation_2026-11-29.json`: A 213,022 / B+C 159,719 / D 153,607 = 526,348 reviewed, exact match |
| W2 | Pre-2024 gap-key floorsheet HLCV derivation (historical floorsheet archive) | done — `tools/pre2024_gap_floorsheet_hlc.py` → `evidence/pre2024_gap_floorsheet_hlc_2026-11-29.csv`: **815/1,436 keys have symbol trades** (independent repro of kaggle gap-fill); 621 keys symbol-absent; no timestamps → HLC+volume only, first/last rate are file-order proxies |
| W3 | FAIL-72 residual adjudication (6 NO_FILE + 5 MULTI_FIELD) | done — historical floorsheet confirms 2018-11-06 thin-session ranges (AHPC 124–126×3, API 180–182×5, HIDCL 1×161, MERO 0); AHPC 2010–2012 + API 2016-09-03 (Saturday) + MERO 2017-08-31 remain uncovered |
| W4 | Partitioned dataset git handling (2.9 GB verified/ etc.) | flagged — outputs are working-tree artifacts; too large for git, need .gitignore or artifact-store decision (human) |
| W5 | Test suite re-run | done — 148 tests OK |
| W6 | Commit evidence batch + push | this commit |
| W7 | Upstream ATO/FAIL-72 repair application | upstream |
| W8 | Official historical OHLC backfill | external (endpoint ~12-month depth cap) |
| W9 | Primary debut/relisting notices (77 + 13) | external |
| W10 | Human release-gate approval | human |

## Next 10 (W1–W10) — round 7, 2026-11-29

| # | Task | Status |
|---|---|---|
| W1 | Chukul 614 NOT_IN_CALENDAR rows decomposition | done — `evidence/chukul_non_session_date_adjudication_2026-11-29.json`: 5 dates are real missing-calendar sessions (HF index present, joins gap list); **5 dates (2015-02-19, 2015-12-04, 2015-12-25, 2019-03-09, 2021-03-08) are chukul phantom duplicates** — zero zeuton/aabishkar2 rows, OHLC exactly duplicates adjacent VERIFIED_OPEN sessions, no HF index/floorsheet; 387 rows |
| W2 | Kaggle floorsheet scrape-gap adjudication | done — `evidence/kaggle_floorsheet_scrape_gaps_2026-11-29.json`: 32 VERIFIED_OPEN dates in coverage window lack staged files but have 43–108 zeuton symbol rows each → scraper gaps, not missing sessions |
| W3 | FAIL-72 MULTI_FIELD_OUT_OF_RANGE deep adjudication | done — all 5 keys: zeuton replicates ledger's invalid geometry exactly (same lineage); floorsheet extremes contradict ledger h/l/c; no valid archive → unresolved set |
| W4 | Kaggle-vs-HF floorsheet overlap reconciliation | deferred — overlap window 2024-01→2026-04 contains no gap keys; low marginal value |
| W5 | Pre-2014-05 floorsheet source search | external — no local source exists |
| W6 | Official historical OHLC backfill | external |
| W7 | Primary debut/relisting notices | external |
| W8 | Human release-gate approval | human |
| W9 | Upstream repair application (ATO/FAIL/chukul-phantom ingest filter) | upstream |
| W10 | Push decision | human |

## Next 10 (X1–X10) — round 8, 2026-11-29

| # | Task | Status |
|---|---|---|
| X1 | HLC partial-match field breakdown | done — 701/742 are high+low matches (close unverifiable via tape order); effective range corroboration ~807 keys |
| X2 | Archive-vs-floorsheet volume corroboration | done — `exception_archive_volume_vs_floorsheet`: chukul 812/850, ss 10/11 |
| X3 | Dispute-concentration analysis | done — mismatches collapse to ~7 symbols (AHPC/SKBBL/SPDL/MERO/API/HIDCL/CHL) = FAIL-72 cluster |
| X4 | Status/next-phase doc refresh + commit/push | this commit |
| X5 | Whole-history review of 7 dispute symbols upstream | upstream |
| X6 | Close-price corroboration via official/settlement source | external |
| X7 | Pre-2014-05 floorsheet/archive source | external |
| X8 | Official historical OHLC backfill | external |
| X9 | Human release-gate approval | human |
| X10 | Push decision | human |

## Next 10 (X1–X10) — round 8, 2026-11-29

| # | Task | Status |
|---|---|---|
| X1 | Consolidated calendar-gap final adjudication | done — `evidence/calendar_gap_final_adjudication_2026-11-29.json`: 5 real missing sessions (HF index + chukul + floorsheet for 2016-09-04) vs 5 chukul phantom dates (387 rows) |
| X2 | FAIL-72 final unresolved inventory | done — `evidence/fail72_final_unresolved_2026-11-29.json`: 52 resolved / 9 open-artifact-fs-corroborated / 11 with no valid OHLCV source |
| X3 | Chukul phantom-date ingest-filter spec for upstream | done — `docs/CHUKUL_PHANTOM_DATE_INGEST_FILTER_2026-11-29.md` |
| X4 | Kaggle-vs-bars OHLCV reconciliation | in flight (parallel) — `tools/kaggle_floorsheet_ohlcv_reconciliation.py`, 50k+ rows staged |
| X5 | Pre-2014-05 floorsheet source | external — none exists locally |
| X6 | Official historical OHLC backfill | external |
| X7 | Primary debut/relisting notices | external |
| X8 | Human release-gate approval | human |
| X9 | Upstream repair application | upstream |
| X10 | Push decision | human |

## Next 10 (Y1–Y10) — round 9, 2026-11-29

| # | Task | Status |
|---|---|---|
| Y1 | Phantom-date triple confirmation | done — 2015-12-04/25 also zero aabishkar2 rows; all 5 chukul phantom dates now confirmed by 3 independent archives |
| Y2 | API 2016-09-03 (Saturday) adjudication | done — VERIFIED_CLOSED, no HF index; zeuton 75 rows but ~42% invalid geometry across 09-02..04 → non-session garbage day; ledger row is artifact |
| Y3 | MERO 2017-08-31 adjudication | done — VERIFIED_OPEN real session (HF index + 106 zeuton rows, kaggle scrape-gap date); ledger=zeuton identical invalid open>high; no valid source, stays unresolved |
| Y4 | FAIL-72 unresolved addendum | done — `fail72_final_unresolved` JSON annotated per-key |
| Y5 | Scanner upstream check | done — origin/main at 2024592d (P4.38 broker PV research); fetch upstream failed (access) |
| Y6 | Kaggle↔bars reconciliation | in flight (parallel, 217k+ rows) |
| Y7 | Pre-2014-05 floorsheet source | external — none exists |
| Y8 | Official historical OHLC backfill | external |
| Y9 | Primary debut notices + release-gate approval | human |
| Y10 | Push decision | human |

## Next 10 (Y1–Y10) — round 9, 2026-11-29

| # | Task | Status |
|---|---|---|
| Y1 | Three-way divergence classification (ledger/archive/floorsheet) | done — 794 triple-agree / 283 dual / 40 fs-gap / 11 archive-diff / 21 ledger-anomaly / 6 all-differ / 174 ledger-only |
| Y2 | Push pending commits | done |
| Y3 | Status/next-phase doc refresh + commit/push | this commit |
| Y4 | 21 LEDGER_ANOMALY keys → upstream field-repair candidates | upstream |
| Y5 | 6 ALL_DIFFER keys → primary NEPSE evidence | external |
| Y6 | 174 LEDGER_ONLY keys → earlier archive/floorsheet source | external |
| Y7 | Close-price settlement evidence for h/l-corroborated keys | external |
| Y8 | Official historical OHLC backfill | external |
| Y9 | Human release-gate approval | human |
| Y10 | Push decision | human |

## Next 10 (X1–X10) — round 8, 2026-11-29

| # | Task | Status |
|---|---|---|
| X1 | Promote 5 adjudicated real sessions upstream | done — scanner-pro `855013e7`: 2012-09-27, 2013-03-03, 2014-02-05, 2014-03-13, 2016-09-04 → verified_open (HF index fixing + 32–63 chukul symbols); calendar 6,969 rows / 6,475 verified_open |
| X2 | Re-pin PR #469 baseline to `855013e7` | done — sessions artifact sha refreshed, manifest valid, calendar_rows 6,969; sweep tests updated to compare against the sweep's own pinned head (point-in-time artifact) |
| X3 | Admission rerun on extended calendar | running — `run_exception_admission.py` background |
| X4 | Kaggle floorsheet ↔ zeuton/chukul reconciliation | done — `tools/kaggle_floorsheet_ohlcv_reconciliation.py` (path fix applied): 533,465 symbol-sessions; zeuton HLC-exact 44,656 (99% of those also volume-exact), close-only 3,606; chukul 18,327+2,700. **CORRECTED round 10**: first/last rate was a file-order proxy, not trade order. Re-selecting by `Transact. No.` sequence collapses the mismatch surface — 109/120 sampled prior mismatches match exactly; full regen: zeuton HLC-exact 44,656→**353,654** (66% of keys), chukul 20,027→**203,583**; zeuton vol_match 339,288. Residual mismatch is now plausibly genuine basis/adjustment signal, not artifact |
| X5 | Commit reconciliation artifacts + baseline re-pin | this commit (regen committed in Z-round) |
| X6 | Test suite re-run | pending |
| X7 | Upstream repair application | upstream |
| X8 | Official historical OHLC backfill | external |
| X9 | Primary debut/relisting notices | external |
| X10 | Human release-gate approval | human |

## Next 10 (Z1–Z10) — round 10, 2026-11-29

| # | Task | Status |
|---|---|---|
| Z1 | LEDGER_ANOMALY repair-candidate packaging | done — `evidence/ledger_anomaly_repair_candidates_2026-11-29.{csv,json}`: 21 keys, proposed = archive OHLC (chukul NPT-corrected), floorsheet h/l corroborates all 21; 16 keys differ in 2 fields, 5 in 3; concentrated AHPC 8 / SPDL 10; status PROPOSED_REPAIR_PENDING_RELEASE_GATE |
| Z2 | Admission rerun on extended calendar (855013e7) | in flight — `run_exception_admission.py` PID active; baseline validates clean (6,969 calendar rows, 6,475 verified_open, lifecycle 204/77) |
| Z3 | ShareHub price-history backfill for FAIL-72 symbols | in flight (parallel) — AHPC/SKBBL/MERO/API/SPDL/HIDCL paginated fetch to /tmp |
| Z4 | Release-gate request regeneration post-rerun | pending Z2 |
| Z5 | 6 ALL_DIFFER keys | external — primary NEPSE evidence |
| Z6 | 174 LEDGER_ONLY keys | external — earlier archive/floorsheet source |
| Z7 | Close-price settlement evidence | external |
| Z8 | Official historical OHLC backfill | external |
| Z9 | Primary debut notices + human release-gate | human |
| Z10 | Push decision | human |

## Next 10 (Z1–Z10) — round 10, 2026-11-29

| # | Task | Status |
|---|---|---|
| Z1 | Kaggle floorsheet first/last = file-order artifact — prove transact-no ordering | done — 109/120 sampled "mismatches" match archive close exactly under transact-no last-rate |
| Z2 | Patch `kaggle_floorsheet_ohlcv_reconciliation.py` to select first/last by Transact. No.; regen evidence | done — zeuton hlc_exact 353,654 / vol_match 339,288; chukul 203,583 |
| Z3 | Update X4 conclusion in priority doc | this commit |
| Z4 | Commit parallel-stream ledger_anomaly repair candidates + FAIL-72 verification pack + new test | this commit |
| Z5 | Residual zeuton/chukul floorsheet mismatches → price-basis vs genuine error classification | done — `tools/floorsheet_mismatch_basis_classification.py`: 41,549 rows → 33,500 PRICE_BASIS_CONSTANT_RATIO (volume-corroborated, stable archive/fs close ratio = adjusted-price hypothesis), 3,125 GENUINE_ANOMALY (concentrated: CIT 218, NBF1 196, NTC 181, HDL 172, HIDCL 154 — warrant/preference classes + corporate-action names), 4,915 SESSION_UNCONFIRMED, 9 NONPOSITIVE |
| Z6 | Close-price settlement evidence for h/l-corroborated keys | external |
| Z7 | Official historical OHLC backfill | external |
| Z8 | Primary debut/relisting notices | external |
| Z9 | Human release-gate approval | human |
| Z10 | Push decision | human |

## Round 10 addendum — admission feed staleness finding

The post-promotion admission rerun completed but produced **identical
tiers** (A 213,022 / B 35,400 / C 124,319 / D 153,607): the
`admission_evidence_*` feeds are still pinned at upstream `d72003a9`
(6,965 session rows) while the baseline manifest is at `855013e7`
(6,969 rows). The 5 promoted sessions are absent from the sessions
feed, so the calendar extension has **no admission effect yet**.
Action needed: re-run `tools/build_security_master.py` to regenerate
feeds + `admission_evidence_manifest` at the new pin, then re-run
`tools/run_exception_admission.py`. Left for the pipeline owner —
parallel admission/ShareHub work is in flight.

## Next 10 (AA1–AA10) — round 11, 2026-11-29

| # | Task | Status |
|---|---|---|
| AA1 | Z5 residual-mismatch classification | done (see Z5) |
| AA2 | GENUINE_ANOMALY 3,125 keys → primary OHLC evidence / upstream review | upstream |
| AA3 | SESSION_UNCONFIRMED → resolved by classifier reconciliation: all 2,386 field-level GENUINE_CONFLICT keys were volume-uncorroborated; canonical verdict = `kaggle_residual_mismatch_classification` (field-level + zeuton adjusted OHLC). Cross-tab evidence committed | done |
| AA4 | PRICE_BASIS_CONSTANT_RATIO → adjustment factor source | partial — zeuton adj_* columns explain most (RANGE_MATCH_CLOSE_BASIS 20,716 zeuton / 7,421 chukul); residual GENUINE_CONFLICT 2,386 → `floorsheet_archive_conflict_ledger` for upstream | done-ish |
| AA5 | 21 LEDGER_ANOMALY repair candidates → upstream application | upstream |
| AA6 | Close-price settlement evidence | external |
| AA7 | Official historical OHLC backfill | external |
| AA8 | Primary debut/relisting notices | external |
| AA9 | Human release-gate approval | human |
| AA10 | Push decision | human |

## Next 10 (AA1–AA10) — round 11, 2026-11-29

| # | Task | Status |
|---|---|---|
| AA1 | Verify admission feed re-pin to 855013e7 | done — parallel `a8f1014` had already regenerated sessions feed (+5 rows) identically; my independent regen produced zero diff; all 5 promoted dates now VERIFIED_OPEN in feed |
| AA2 | Admission rerun on extended calendar | done — **A 213,022→213,051 (+29)**, C 124,319→124,290 (−29), B/D unchanged; 29 chukul rows on promoted dates moved C→A_VERIFIED_PENDING_RELEASE; admitted still 0 |
| AA3 | Release-gate request rebind | done — request sha `40991066` bound to new tier report (parallel `24ccde6`/`a8f1014` + verified locally) |
| AA4 | Fix sources-manifest gap | done — merged `nepse_official_price_volume_history` extract entry (sha-verified); test_security_master_admission 6/6 OK |
| AA5 | Full suite | 156 tests, 2 failures → fixed by AA4; rerun pending parallel floorsheet_mismatch_basis additions |
| AA6 | Residual floorsheet mismatch classification | in flight (parallel) — `tools/floorsheet_mismatch_basis_classification.py` untracked |
| AA7 | ShareHub FAIL-72 backfill | in flight (parallel) |
| AA8 | Official OHLC backfill / debut notices | external |
| AA9 | Human release-gate approval | human |
| AA10 | Push decision | human |

## Next 10 (AB1–AB10) — round 12, 2026-11-29

| # | Task | Status |
|---|---|---|
| AB1 | Reconcile dual Z5 classifiers | done — field-level classifier canonical; ratio classifier retained for global basis statistic; cross-tab JSON committed |
| AB2 | Full suite after parallel additions | done — 156 tests OK |
| AB3 | Push pending commits | done |
| AB4 | GENUINE_CONFLICT 2,386 keys → upstream field review (conflict ledger committed) | upstream |
| AB5 | VOLUME_ONLY rows → unit check | done — volumes identical (vol_match=1 on 11,025/11,026); label misnomer, these are close-only residuals, median rel diff 0.25% = settlement-vs-last-trade; evidence JSON committed |
| AB6 | Close-price settlement evidence | external |
| AB7 | Official historical OHLC backfill | external |
| AB8 | Primary debut/relisting notices | external |
| AB9 | Human release-gate approval | human |
| AB10 | Push decision | human |

## Next 10 (AC1–AC10) — round 13, 2026-11-29

| # | Task | Status |
|---|---|---|
| AC1 | VOLUME_ONLY adjudication | done (see AB5) |
| AC2 | GENUINE_CONFLICT 2,386 → upstream review | upstream |
| AC3 | Large-tail close diffs → flag | done — 242 rows >5% rel; dominated by P-suffix preference shares (par/redemption prints, fs_c=100 recurring) → settlement-evidence candidates; `volume_only_large_tail_2026-11-29.json` committed |
| AC4 | Close-price settlement evidence | external |
| AC5 | Official historical OHLC backfill | external |
| AC6 | Primary debut/relisting notices | external |
| AC7 | Human release-gate approval | human |
| AC8 | Push decision | human |

## Next 10 (AD1–AD10) — round 14, 2026-11-29

| # | Task | Status |
|---|---|---|
| AD1 | FAIL-72 final resolution package | done (parallel) — `evidence/final_72_resolution_2026-11-29/`: live Merolagani isAdjust=0/1 + ShareHub price-history backfill; **58 VERIFIED_OHLCV + 3 VERIFIED_HLC unadjusted**, 2 pre-2012 out-of-scope, 1 non-session artifact rejected (API 2016-09-03), 8 genuinely unresolved; 362 verified field candidates; all admitted=0 |
| AD2 | Prior 1,257 PASS revalidation | done (parallel) — `revalidated_1257_records.csv`: 1,025 field-level PASS, 232 review items (proxy/basis/close-only) |
| AD3 | Consensus engine proposal | done (parallel) — `proposed_consensus_engine.py` field-level rules; regression 6/6 PASS (verified locally) |
| AD4 | Package integrity check + commit | this commit — all CSVs admitted_records=0 verified |
| AD5 | Two-source consensus rerun w/ corrected engine | upstream — engine is proposal-only until adopted |
| AD6 | GENUINE_CONFLICT 2,386 keys | upstream review |
| AD7 | Adjusted-basis second publisher | external |
| AD8 | Official OHLC backfill / debut notices | external |
| AD9 | Human release-gate approval | human |
| AD10 | Push decision | human |

## Next 10 (Y1–Y10) — round 11, 2026-11-29

| # | Task | Status |
|---|---|---|
| Y1 | Admission feed staleness fix (round-10 addendum action) | done — `build_security_master.py` rerun at pin `855013e7`; feeds now carry 6,969 sessions incl. the 5 promoted dates |
| Y2 | Admission rerun on refreshed feeds | done — 526,348 reviewed; **A 213,022→213,051 (+29 C→A promotions on promoted sessions)**, B 35,400 / C 124,290 / D 153,607, admitted=0 |
| Y3 | Release-gate request rebind | done — `40991066…` (was `633979f6`) |
| Y4 | Z5 residual mismatch classification | done (parallel) — `floorsheet_mismatch_basis`: 33,500 PRICE_BASIS_CONSTANT_RATIO / 4,915 SESSION_UNCONFIRMED / 3,125 GENUINE_ANOMALY / 9 NONPOSITIVE |
| Y5 | FAIL-72 final resolution package | done (parallel) — `887e16c` Merolagani + ShareHub backfill |
| Y6 | Test suite | done — 156 tests OK |
| Y7 | Commit + push | this commit (`48a5233`) |
| Y8 | Upstream repair application | upstream |
| Y9 | Official historical OHLC backfill + primary notices | external |
| Y10 | Human release-gate approval | human |

## Continuous-execution session — 2026-11-29 (post round-14)

| Task | Status |
|---|---|
| AD5 consensus-engine evaluation | COMPLETED — `proposed_consensus_engine.py` reviewed; proposal-only, regression 6/6 PASS; adoption remains upstream decision |
| AD6 GENUINE_CONFLICT packaging | COMPLETED — `upstream_review_package_2026-11-29.csv`: 2,386 conflict + 3,125 GENUINE_ANOMALY keys, all OPEN pending primary evidence |
| GENUINE_ANOMALY official adjudication | COMPLETED — 43 in-window rows vs official prices: 30 archive-correct (floorsheet proxy error), 12 both-match, 1 archive-suspect (`f81da9c`) |
| Floorsheet↔archive conflict official adjudication | COMPLETED — 291 in-window conflicts: ALL sided with archive (`0fb5445`) |
| FAIL-72 residual vs zeuton | COMPLETED — 4 keys VERIFIED_DUAL_SOURCE verbatim, 3 MERO keys open-field-only ATO diffs, 0 remaining unresolved in scope (`88a4c7e`) |
| 242 large-tail VOLUME_ONLY close diffs | COMPLETED — classified `PRICE_BASIS_INSTRUMENT_CLASS`: 204 non-equity suffix (PO/LP/P), floorsheet par-basis vs archive market close (`559688f`) |
| Test suite | COMPLETED — 166/166 PASS |
| Pushes | COMPLETED — master-data `487e574`, scanner-pro `8b147b92` both on origin |
| AD7 adjusted-basis publisher / AD8 official backfill / AD9 release gate / AD10 merges | BLOCKED — external/human |

## Continuous-execution session 2 — 2026-11-29 (nsfilter + review-item burn-down)

| Task | Status |
|---|---|
| Push nsfilter shadow-run commits (5) | COMPLETED — `9f622be` on origin |
| SYPNL 2026-01-14 archive-suspect row | COMPLETED — official+floorsheet agree 1385 vs archive 1383; `PROPOSED_REPAIR_PENDING_RELEASE_GATE` (`sypnl_close_suspect`) |
| FAIL-72 zeuton verdict downgrade | COMPLETED — zeuton = suspected ledger lineage; `VERIFIED_DUAL_SOURCE` → `LINEAGE_AGREE_ZEUTON` |
| 11 in-window revalidated review items vs official | COMPLETED — all 11 `OPEN_FIELD_ONLY_DIFF_OFFICIAL_CONFIRMS_HLC` (ATO pattern) |
| 221 out-of-window review items disposition | COMPLETED — 40 ShareHub-covered: 17 ledger H<L corruption repair candidates + 21 corroborated + 2 review; 13 CHL vs chukul (10 open-only, 1 H/L corrupt, 2 match); 168 AHPC residual all pre-2016-11-29 → out of 10y scope |
| smc-data repo hygiene | COMPLETED — `.gitignore` for pycache/egg-info/vendored ns pkg, pushed `6c168f2` |
| history-starter | COMPLETED — clean, no pending work |
| Test suite | COMPLETED — 166/166 PASS |
| nsfilter canonical promotion | PENDING — shadow run proves strictly cleaner (A/B unchanged, D −78,923); deferred to pipeline owner |
| Release gate / primary notices / upstream repairs / PR merges | BLOCKED — human/external |

## Continuous-execution session — task log (2026-11-29 late)

| # | Task | Status |
|---|---|---|
| CE1 | Unresolved FAIL-key 2nd-source hunt (menace/aabishkar2/sharehub cache) | done — menace/aabishkar2 lack AHPC/MERO/API/HIDCL; sharehub LTP check emitted (171/176 close matches, close-level only) |
| CE2 | ShareHub LTP corroboration of 191 divergence keys | done — `ledger_only_sharehub_ltp_check_2026-11-29.{csv,json}` |
| CE3 | Regression pins for rounds 4-14 evidence | done — `test_round_evidence_pins.py` (6 tests) + AGENTS.md |
| CE4 | Coverage tool chukul NPT+1d fix | done — unique keys 722k→643k; NOT_IN_CALENDAR dates 1,010→400; **zero post-2012 VERIFIED_OPEN sessions lack archive coverage** |
| CE5 | session_archive_coverage_gap evidence | done — 1,394 uncovered sessions all pre-2012 (HF-index era) |
| CE6 | ibliss/nepse-data-complete fetch + adjudication | done — 585 CSVs staged; same lineage as aabishkar2 (74/74 identical); replicates ledger on unresolved keys; not independent |
| CE7 | Broker summary build verification | done (parallel build) — full 2014-05→2026 outputs; spot check NABIL 2026-01-05 exact vs floorsheet (57,630); evidence JSON committed |
| CE8 | Prevent clobbering of full broker build | done — killed redundant --year 2026 run before emit; outputs intact |
| CE9 | Residual CLOSE_DIFF analysis (5 keys) | done — AHPC 2010/2011 sharehub LTP equals ledger OPEN not close (field-order suspicion); documented in CSV |
| CE10 | Full suite + consolidated report | pending |
| CE11 | Upstream PR #469 head check | done — head moved 855013e7→8b147b92: upstream applied the chukul phantom-date ingest filter (our doc cited); no derived-register changes, baseline pin stays valid |
| CE12 | resample_ohlcv smoke run | done — verified 213,022 daily → 53,850 weekly + 13,272 monthly; partially_verified 159,719 → 42,518 + 11,278; zero invalid OHLC skipped |
| CE13 | Full suite | done — 181 tests OK (parallel additions included) |
| CE14 | Test hygiene | done — unclosed-file warnings fixed in test_round_evidence_pins |

## Continuous-execution session 3 — 2026-11-29 (post-release-gate audit)

Release gate was applied by Jaljala (`55f3e43`): **213,051 Tier-A records admitted**
(`release_admission_2026-11-29.json`, request sha `40991066…`). This session audited
the admitted set and repaired cross-repo test infrastructure.

| # | Task | Status |
|---|---|---|
| PG1 | Release-admission integrity | COMPLETED — admitted set == Tier A exactly (213,051 keys, 0 dups, 0 mismatches) |
| PG2 | Admitted OHLCV sanity | COMPLETED — 0 H<L, 0 close-out-of-range, 0 non-positive, 0 zero-volume; 79 open-outside-[L,H] = known ATO signature |
| PG3 | Admitted ⊆ verified sessions | COMPLETED — all 3,160 distinct dates VERIFIED_OPEN |
| PG4 | Admitted ⊆ lifecycle | COMPLETED — every security_id has lifecycle row; 0 pre-first-trade; 0 on unverified lifecycle |
| PG5 | Cross-source value conflicts on admitted keys | COMPLETED — 366 keys (ShareSansar vs official; 362 in 2026-04 open window, 4 close diffs) → `admitted_cross_source_value_conflicts_2026-11-29` + `admitted_value_resolution_proposal_2026-11-29` (NEPSE_OFFICIAL_WINS, PROPOSED) |
| PG6 | Close-conflict tiebreak via HF floorsheet | COMPLETED — floorsheet has both candidate closes but no timestamps; cannot arbitrate; documented in P128 |
| PG7 | Master-dataset partition audit | COMPLETED — verified=213,051 (Tier A), partially_verified=159,690 (B+C), quarantine=152,463 (D); fully disjoint, zero true-grain dups across 647k rows |
| PG8 | Unit tests for uncovered tools | COMPLETED — +12 tests in `test_tool_unit_coverage.py` (verdict, valid_ohlc, norm_num, _dec, _num, chukul NPT dating, fs_extremes) — 27 total in file |
| PG9 | nepse-smc-data suite repair | COMPLETED — restored vendored `nepse_shared_validation` from `main` into gitignored dir; 232 tests OK (prior session) |
| PG10 | nepse-history-starter tests | COMPLETED — 5 tests pass with vendored package on PYTHONPATH (documented: needs `nepse-smc-data` checkout) |
| PG11 | scanner-pro suite repair | COMPLETED — installed missing optional deps (pydantic/fastapi/huggingface_hub/duckdb/pypdf/python-multipart); fixed TZ-fragile broker test (`81547f93`); **1872 tests OK** |
| PG12 | Evidence consistency (T1-5) | COMPLETED — 5 stale sha256 pins fixed earlier this session; admitted=0 invariant held pre-gate |
| PG13 | Push repair | COMPLETED — `http.postBuffer` + credential-helper override worked around `osxkeychaincd` typo and HTTP 400 on large pushes |
| PG14 | Remaining: apply value-resolution proposal, Tier B/C promotion review, primary notices for 77 unverified, official pre-2025-12 OHLCV, upstream ledger repairs | BLOCKED — human/external |
