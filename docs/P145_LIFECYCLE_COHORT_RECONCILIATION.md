# P145 — Lifecycle cohort reconciliation and boundary regression

Date: 2026-12-01 · `admitted_records=0` · review-only; nothing promoted.

## Task 1 — authoritative denominator (62 vs 77)

Machine-readable: `evidence/p145_lifecycle_cohort_reconciliation_2026-12-01.json`.

- **Scanner register (promotion denominator): 62 unverified** at PR #469 head
  `e86b94de` — `valid_from_evidence_status=unverified` in
  `nepse_equity_lifecycle_coverage_input_2026-11-26.csv` (119 primary / 59
  archive-match / 41 secondary-notice verified).
- **Master-data sweep (stricter review queue): 77 unverified** —
  `lifecycle_evidence_status=unverified` in
  `symbol_level_first_trade_sweep_2026-11-30.csv`.
- **Relationship: 62 ⊂ 77.** Zero scanner-only; 15 master-data-only:
  ACLBSL, HEI, HLI, LSL, MLBBL, PMLI, PRIN, RIDI, SALICO, SGIC, SJLIC, SPIL,
  SRLI, SWMF, UAIL — all `verified_secondary_first_trade_archive_match` on the
  scanner but held by stricter master-data coverage checks (13
  HISTORICAL_COVERAGE_INCOMPLETE_REVIEW; HEI/SWMF EARLIER_INDEPENDENT).
- **Authoritative blocker set = the 62.** The 15 are coverage-review flags,
  not promotion blockers under scanner rules.

## Task 2 — eight identity-boundary cases vs NEPSE classification

Cross-checked `data/evidence/raw/nepse/security-classification/2026-11-28/
parsed-classification.json` (PR #469 head) against Chukul continuity:

| Symbol | Sec.ID | ISIN | listingDate | tradingStartDate | capitalGainBaseDate |
|---|---|---|---|---|---|
| CZBIL | 348 | NPE011A00004 | 2017-01-10 | 2017-01-10 | 2006-12-29 |
| GBIME | 341 | NPE017A00001 | 2017-07-26 | 2017-07-26 | 2006-12-29 |
| JBBL | 418 | NPE061A00009 | 2017-11-24 | 2017-11-24 | 2001-07-16 |
| KBL | 142 | NPE021A00003 | 2017-09-06 | 2017-09-06 | 2006-12-29 |
| MNBBL | 474 | NPE075A00009 | 2015-09-22 | 2015-09-22 | 2001-07-16 |
| PCBL | 357 | NPE031A00002 | 2017-07-07 | 2017-07-07 | 2001-07-16 |
| SADBL | 472 | NPE093A00002 | 2017-07-26 | 2017-07-26 | 2001-07-16 |
| SANIMA | 171 | NPE032A00000 | 2017-02-07 | 2017-02-07 | 2006-12-29 |

For all 8: `listingDate == tradingStartDate` (a single corporate-event date)
while `capitalGainBaseDate` (2001/2006) proves the instrument predates it —
primary-source corroboration of entity continuity, consistent with the Chukul
continuous-trading finding (P144). Contrast NIMB (id 132): listingDate
1987-08-24 ≠ tradingStartDate 2017-07-23 — fields never updated for the
successor, matching the P137 ticker-reuse boundary. Still no first-trade
certificate; status stays `unverified`.

## Task 3 — P141 classifier regression vs the 8 cases

Ran `backend/app/symbol_identity_boundaries.py` (branch
`fix/nimb-sail-identity-provenance-p141` @ `1095f96d`, read-only) against all
8 symbols at pre-start, start and recent dates: **zero boundary
classifications** — corporate-event continuity is NOT flagged as ticker reuse.
NIMB control probes classify correctly
(PREDECESSOR_SECURITY_CONTAMINATION ≤2023-01-10, IDENTITY_TRANSITION_GAP
2023-01-11..22, SUCCESSOR_SECURITY ≥2023-02-23). Registry contains only NIMB.

## Task 4 — pre-archive-boundary continuity (36 cases)

`evidence/p145_prearchive_boundary_continuity_2026-12-01.json` — full tier is
**36** symbols (27 within the scanner-62 + 9 scanner-verified). Exchange start
dates are 2007–2014, all BEFORE Chukul coverage (~2012+), so continuity
through start is untestable — `continuous_through_start=false` for all 36 is a
coverage artifact, not evidence of a break. Chukul first bars cluster at the
archive boundary (2012-01-01/05/09/12/16, 2012-02-01, 2012-04-30, 2012-06-10,
2012-09-20, 2013-07-14/17, 2013-09-08, 2013-10-08, 2014-01-15/22/27,
2014-02-05, 2020-07-19 [NICL], 2019-07-02 [NABIL]). Per-symbol Chukul SHA-256
recorded. Notable: NABIL and NICL Chukul series begin 2019/2020 — sparse or
re-listed coverage, flagged for review. These cases remain genuinely blocked
on pre-2012 primary sources.

## Task 5 — lineage-collapse agreements (17 cases)

After removing ShareSansar-lineage archives (sharesansar + zeuton), 17
symbols show **4-source agreement** (chukul, menace, sharehub_ltp, srijan) on
one first-positive date each — genuine multi-source corroboration, not
duplication. 13 of the 17 are already scanner-verified; GBIME/SANIMA/IGI remain
unverified for identity/coverage reasons unrelated to date agreement. No new
promotion made.

## Task 6 — admission-invariant CI test

`test_admission_invariant.py` (3 tests, PASS ~13s): scans every committed
`evidence/**/*.json` for nonzero `admitted_records` (recursive), every CSV
`admitted_records` column, and asserts `release_gate.apply_gate` on the
committed state returns `admitted=0` (current request/approval SHA mismatch
keeps it fail-closed). Runs in existing `master-admission.yml` unittest
discovery — no workflow change needed.

## Task 7 — synthetic backup→verify→restore drill

`evidence/p145_synthetic_backup_restore_2026-12-01.json` on scanner main
`e2e28960`: persist → audit(`integrity_ok`) → `create_evidence_backup` →
`verify_evidence_backup`(`verified`) → `restore_evidence_backup`
(`restore_verified`) → post-restore audit(`integrity_ok`). Status
`synthetic_backup_restore_passed`. **Synthetic only** — temp dirs, no off-host
destination, no quiescence proof, no encryption; does not evidence production
durability.

## Task 8 — PR exact-head matrix (verified live 2026-12-01)

| PR | Head | Base | CI | Status |
|---|---|---|---|---|
| #469 | `e86b94de` | main | all green | draft; 62 unverified |
| #471 | `3cc95909` | main | — | draft; stale base `2024592d`, overlaps #469 files |
| #522 | `0c01b1dd` | main | all green incl. portfolio-tests | draft |
| #526 | `78ff5f11` | main | green (drill run 46481018181) | open, review-ready |
| #527 | `10806c11` | main | green (drill run 46486888050) | open |
| #528 | `fc8710fa` | main | unit-tests green | open, P143 docs |
| #529 | `1095f96d` | p4114 branch | all green | open; rebased by parallel workspace |

## Task 9 — #471/#469 overlap resolution plan

Overlap: `nepse_equity_lifecycle_coverage_input_2026-11-26.csv`,
`nepse_security_lifecycle_events_2026-11-26.csv`,
`test_security_lifecycle_event_ledger.py`, `P4_11_4` doc. #471 is based on
`2024592d` (pre-#469-merge). Plan: land #469 first; rebase #471 onto its head —
its NMLBBL/SMPDA rows are additive and should merge cleanly; whichever lands
second must re-run `test_security_lifecycle_event_ledger.py` and the lifecycle
input validator to prevent duplicate lifecycle events. Original evidence
preserved; no deduplication by deletion.

## Task 10 — consolidated owner decisions (see register update)

P01 calendar ruling (paired 09-03/09-04), independent reviews for
#522/#523/#525/#526/#527/#528/#469/#471/#529, stale-stack closures
(#78/#79/#81/#82/#83), off-host backup ops, primary lifecycle evidence
requests per cohort.

---

## Evidence-closure addendum (2026-12-01, second pass)

Commit SHAs: master-data `b689de1ff805d79837a689fa66a318e03c8b1457`
(https://github.com/jaljala044/Nepse-master-data/commit/b689de1ff805d79837a689fa66a318e03c8b1457);
register `5e93fea4dcb8a020c0151056f1479ebfb78f7209`
(https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/5e93fea4dcb8a020c0151056f1479ebfb78f7209).

### Item status

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | 62/77 cohort reconciliation | **VERIFIED** | Set proof executed programmatically (assertions: 62⊂77, ∅ scanner-only, 15 md-only, union=77); committed artifact `evidence/p145_lifecycle_cohort_reconciliation_2026-12-01.json` agrees byte-for-byte on symbol sets. Reproduce: `python3 - <<'EOF'` script in session log — sources: `git show e86b94de:…/nepse_equity_lifecycle_coverage_input_2026-11-26.csv` + `symbol_level_first_trade_sweep_2026-11-30.csv`. |
| 2 | Eight-case ISIN/security_id continuity | **PARTIALLY VERIFIED** | NEPSE classification capture 2026-11-28 (`parsed-classification.json` @ #469 head): ISIN+security_id stable in snapshot; listingDate==tradingStartDate with capitalGainBaseDate 2001/2006 = corroboration of pre-existence, **not** standalone proof — no historical ISIN chain or first-trade certificate exists. Chukul continuity (P144) is consistent but coverage-bounded at ~2012. |
| 3 | P141 classifier regression | **VERIFIED** | Ran on `fix/nimb-sail-identity-provenance-p141` @ `1095f96d`: 0 boundary hits for 8 cases; NIMB probes classify CONTAMINATION/GAP/SUCCESSOR correctly. Read-only; branch untouched. |
| 4 | 36-case pre-archive cohort | **VERIFIED** | Correction 27→36 explained: full sweep tier = 36; the 27 figure counted only the scanner-62 subset. Added 9 scanner-verified IDs: AHPC, FMDBL, KMCDB, NBL, NLG, SHPC, SINDU, SKBBL, SLBBL. No double counting — one tier per symbol, `len(pre)==len(set(pre))` asserted. Evidence `evidence/p145_prearchive_boundary_continuity_2026-12-01.json` with per-symbol Chukul SHA-256. |
| 5 | 17 lineage agreements | **PARTIALLY VERIFIED** | Four agreeing lineages: chukul (Chukul API), menace (menaceXnadin), sharehub_ltp (ShareHub monthly LTP), srijan (srijan_nepse_data) — distinct community scrapers but ALL mirror NEPSE-published data; "independent" = independent collection only. zeuton+sharesansar excluded as ShareSansar lineage (AGENTS.md documented). Genuine corroboration of first-positive *observation*, not exchange-primary certification. |
| 6 | Admission-invariant CI | **VERIFIED** | `test_admission_invariant.py` — 3 tests; CI run https://github.com/jaljala044/Nepse-master-data/actions/runs/46523967286 on `b689de1ff8`: **274 tests, 15.878s, success** (full discovery, not 12). |
| 7 | Synthetic backup drill | **VERIFIED (synthetic)** | `evidence/p145_synthetic_backup_restore_2026-12-01.json`: tempdir paths only, fixture manifest `rights_status=unknown`; create→verify→restore→audit all pass on main `e2e28960`. Remaining production controls: off-host mount, writer quiescence proof, encryption/key custody, real restore drill, retention execution, scheduling/alerting — all owner/ops. |
| 8 | PR/CI matrix | **VERIFIED** | Live API check 2026-12-01; heads: #469 `e86b94de`, #471 `3cc95909`, #522 `0c01b1dd`, #526 `78ff5f11`, #527 `10806c11`, #528 `fc8710fa`, #529 `1095f96d`. |
| 9 | #471/#469 overlap plan | **PARTIALLY VERIFIED** | Plan documented; not executed — requires #469 merge first (external). |
| 10 | Owner-decision memo | **VERIFIED** | Register `5e93fea4` + this doc's decision list. |

### admitted=0 verification

- `test_admission_invariant` asserts zero nonzero `admitted_records` across all
  committed `evidence/**/*.json` + CSV columns — PASS in CI run 46523967286.
- `release_gate.apply_gate` on committed state returns `admitted:0` with
  `request_sha256_mismatch` (approval exists but hash doesn't match request).\n- `test_release_gate.py` (7 tests PASS): wrong request hash, rejected decision,
  missing reviewer, tampered assignments all admit 0 — malformed/unsigned
  approval cannot admit records (fail-closed verified).

### Remaining BLOCKED items

- P01 calendar rulings — authorized decision required.
- Lifecycle promotions — primary NEPSE evidence missing.
- Real backup operations — owner/ops dependencies.
- PR merges — independent human review required.
