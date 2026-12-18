# P307 — Verified Replacement OHLCV Values and Admission Requests (Issue #28)

Generated: 2026-12-01 · Branch: `p311/verified-value-recovery` · Base: PR #29 (`c644226`) which includes P301 adjudication + P296–P305 chronology work + P306 field eligibility.

`admitted_records=0` · `production_activation=false` — corrected records are **submitted for independent approval**; nothing is canonically admitted by this pipeline.

## Method

For each of the 1,352 P301-adjudicated gaps (`date,symbol`), candidate values were collected from independent local lineages:

| Group | Members | Votes on |
|---|---|---|
| `G_FS` floorsheet tape | P213 recon v2 (kaggle/rajeevpaudel/nepse_historical — byte-identical compilations = ONE source) | high, low, volume, turnover, txn_count only — never open/close (chronology unverified, P286) |
| `G_CHUKUL` | chukul_historydata published daily (+ ten_year rows whose `primary_source=chukul_unadjusted`) | all published OHLCV |
| `G_SRIJAN` | srijan daily + zeuton `nepse_prices` + ibliss + ten_year `srijan_unadjusted` rows | all published OHLCV |

**Lineage verification (empirical, per-record):** ibliss is value-identical to srijan on 720/720 and zeuton on 721/721 overlapping records → folded into `G_SRIJAN` as a member (same lineage, not independent). ibliss matches chukul on only 582/721 → genuinely distinct lineages confirmed. `ten_year_ohlcv` is a mixed compilation routed per-row by `primary_source` (all 870 covered rows are `chukul_unadjusted` → `G_CHUKUL`). Members of a group that disagree on a field make the group `DISPUTED` and it abstains.

**Correction rule (fail-closed):** a field is `CORRECTED` only when ≥2 distinct lineage groups report the same value. Dissenting groups are recorded, not hidden. Single-group fields stay `UNRESOLVED_SINGLE_SOURCE`. No interpolation, winner-picking, or chronology inference. Published daily open/close are official NEPSE-published values and are used directly per issue #28 (no floorsheet chronology proof required).

## Results — all 1,352 records processed (batch 00 = 14 consensus candidates, then 14 batches of ≤100)

Field-level outcomes (9,464 field rows):

| Field | CORRECTED | UNRESOLVED_SINGLE_SOURCE |
|---|---:|---:|
| open | 1,094 | 258 |
| high | 1,352 | 0 |
| low | 1,352 | 0 |
| close | 1,173 | 179 |
| volume | 1,352 | 0 |
| turnover | 1,222 | 130 |
| txn_count | 0 | 1,352 (single-source by nature) |

- **Records with ≥1 corrected field: 1,352 / 1,352**
- **Correction requests emitted: 1,352** (`ADMIT_CORRECTED_FIELD_VALUES`, each carrying corrected fields, unresolved fields, per-field group votes, dissent, and `requires: independent_reviewer_approval_and_release_gate`)
- **Approved: 0 · Admitted: 0** — pending independent review
- Unresolved open (258) / close (179) are genuine published-lineage disagreements (chukul ≠ srijan-lineage) with no floorsheet vote on open/close — correctly remain quarantined.
- Unresolved turnover (130) = published-vs-floorsheet turnover disagreement without a second published agreement.

### Batch 00 — the 14 P301 consensus candidates

All 14 verified and corrected, e.g.:
- `P266-OHV-2015-08-06-KMCDB` volume → **4,194** (G_CHUKUL+G_SRIJAN; floorsheet 4,214 dissenting — matches P301 `SECONDARY_CONSENSUS_CHUKUL_SRIJAN`)
- `P266-OHV-2015-11-03-BARUN` volume → **620** (G_FS+G_SRIJAN; chukul dissenting — matches `SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN`)

Open/close on the 14 are corrected only where both published lineages agree; BARUN open remains unresolved (genuine lineage split).

## Evidence files

- `evidence/p307_corrected_records_batch_00..14_2026-12-01.csv` — per-field corrected values, status, supporting/dissenting groups
- `evidence/p307_admission_requests_batch_00..14_2026-12-01.json` — record-level approval requests
- `evidence/p307_verified_value_recovery_2026-12-01.json` — summary, lineage check, source file SHA-256 manifest (chukul 2015/2016, zeuton)
- `tools/p307_verified_value_recovery.py`, `test_p307_verified_value_recovery.py` (10 tests)

## Boundaries

- No canonical admission, no self-approval, no production activation.
- txn_count remains single-source (floorsheet only) — not corrected.
- Close-semantics subset (130) resolved only where published close consensus exists; semantics documented as official published close vs floorsheet last-trade.
- Corporate-action basis unchanged (`UNRESOLVED_NO_EXDATE_EVIDENCE`); zeuton `adjustments` annotations recorded as context, not ex-date evidence.
