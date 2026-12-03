# Consolidated review package — pending human decisions (2026-11-29)

One-pass sign/deny package for every non-destructive proposal currently
waiting on human review. Nothing in this document mutates admitted data;
each set lists its evidence artifact, SHA-256 pin, and decision options.

Admission state: 213,051 Tier-A records admitted (`release_admission_2026-11-29.json`,
request sha `40991066…`, reviewer Jaljala).

---

## Set A — Admitted cross-source value conflicts (366 keys)

Admitted records where ShareSansar and the NEPSE official daily-price feed
disagree: **362 open diffs** (concentrated 2026-04, ATO prevClose-as-open
signature) + **4 close diffs** (incl. SABBL 914 vs 902).

- Proposal: `evidence/admitted_value_resolution_proposal_2026-11-29.csv`
  sha256 `f48e0a079a1ae7cad292d5514ea6cec57d44d63ce4dcbe0794732cc9db81489a`
- Policy: `NEPSE_OFFICIAL_WINS` — exchange primary tier supersedes archive
- Status: PROPOSED, `admitted_records_changed: 0`
- Analysis: `docs/P128_POST_ADMISSION_VALUE_CONFLICT_AUDIT_2026-11-29.md`
- **Decision**: approve official-wins for the 366 keys / approve open-only /
  reject (keep archive values)

## Set B — Open-field repairs (11 proven + 571 archive-scope)

Root cause proven: exception-ledger `open` == exchange `previousDayClosePrice`
on every checked key; official `openPrice` is the true session open.

- Ledger scope: `evidence/open_field_repair_proposal_2026-11-29.csv`
  sha256 `81ddc1df3f0530aa018a7c1615cfde260520134a4e2a734d5f1a99c5ec385ce4` (11 keys)
- Archive scope: `evidence/open_field_repair_archive_2026-11-29.csv`
  sha256 `99702ee462af6f62748b5f49dff14255e68c443a6e8aa40c27fdffbbaf2a5583`
  (571 keys, 568 effective changes, 3 no-op)
- Basis: `evidence/nepse_official_field_resolution_2026-11-29.csv`
- **Decision**: approve ledger-scope only / approve both scopes / reject

## Set C — Floorsheet-contradicted exception rows (5 keys)

From `tools/exception_register_floorsheet_audit.py` over all 1,333 register
rows (`evidence/exception_register_floorsheet_audit_2026-11-29.csv`):

| Symbol | Date | Flag | Finding |
|---|---|---|---|
| MERO | 2017-04-27 | OPEN_OUTSIDE_RANGE | floorsheet range differs → repair candidate |
| MERO | 2017-05-22 | OPEN_OUTSIDE_RANGE | floorsheet range differs → repair candidate |
| AHPC | 2018-11-06 | OTHER_OHLC_INVARIANT | thin session (3 trades); multi-field verdict stands |
| API | 2018-11-06 | OTHER_OHLC_INVARIANT | thin session (5 trades); multi-field verdict stands |
| AHPC | 2019-09-19 | OTHER_OHLC_INVARIANT | register volume ~6× floorsheet → undercount candidate |

- Context: 862/1,333 rows corroborated (798 = H/L/C/V match, open differs =
  ATO signature); 450 pre-2014 have no floorsheet coverage
- Doc: `docs/P130_EXCEPTION_REGISTER_FLOORSHEET_RESIDUALS_2026-11-29.md`
- **Decision**: approve MERO×2 + AHPC-volume repairs / reject / defer

## Set D — Corporate-action suspects (80 events, 43 admitted)

Unverified overnight-gap events (candidate bonus/rights/splits). Canonical
dataset is RAW/unadjusted — no price adjustment has been applied anywhere.

- Register: `evidence/corporate_action_suspect_register_2026-11-29.csv`
  sha256 `30a01c4fef739d9eccf362562b85028029a8fa5eb458d3d845e5e4839ffbedd4`
- Consumer warning emitted: `evidence/admitted_data_caveats_2026-11-29.csv`
  (43 admitted pairs; `prev_admitted_session` is the correct join date —
  register `prev_admitted_date` can be a weekend)
- Classification: 42 candidate_unverified, 1 rights_issue_confirmed,
  remainder mixed; upstream source `corporate_action_candidates_2026-11-29.csv`
- **Decision**: accept raw-basis + caveat manifest (done) / commission
  adjustment factors / individually verify high-impact events

## Set E — Ledger-anomaly + final-72 repair candidates

- `evidence/ledger_anomaly_repair_candidates_2026-11-29.csv`
  sha256 `7e015f5d65e2588a369d14976e6e9144fded27157400d31cf3ddc837209b3657`
  — 21 LEDGER_ANOMALY keys; proposes archive OHLC (Chukul, NPT-corrected)
  with floorsheet h/l corroboration on all 21; close single-source where
  floorsheet last-trade differs
- `evidence/final_72_resolution_2026-11-29/` — FAIL-72 final package:
  58 VERIFIED_OHLCV + 3 VERIFIED_HLC unadjusted, 362 verified field-level
  candidates, 11 unresolved (4 single-source, 3 floorsheet-only, 1 no-source,
  remainder out-of-scope/rejected)
- **Decision**: approve archive-OHLC substitution for the 21 / approve the
  362 field candidates / reject

---

## Already resolved (no action needed)

- Release gate: APPLIED — 213,051 admitted
- P4.23 87 conflicts: arbitrated (floorsheet VWAP confirms canonical side 85/86)
- Repeat-pair adjudication, gap classification, calendar extension: complete

## Suggested sign-off format

For each set: `APPROVE <scope>` / `REJECT` / `DEFER <reason>` — apply via
the same mechanism as `release_gate.py` once decided.
