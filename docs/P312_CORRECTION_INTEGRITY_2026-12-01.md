# P312 — Correction Pipeline Integrity Hardening (PR #33 follow-up, issue #28)

Generated: 2026-12-01 · Branch: `p312/correction-integrity` · Base: PR #33 (`ec5492fd`)

The original PR #33 correction package (`p307_*`) is **preserved untouched**. This versioned successor emits `p312_*` outputs with stricter validation. `admitted_records=0`, `production_activation=false`.

## Defects fixed (V01–V09)

| Defect | Fix |
|---|---|
| V01 lineage proof | Groups require documented acquisition paths (P159 zeuton≡srijan, CE6 ibliss≡aabishkar2, P213 floorsheet lineage, chukul_historydata). ibliss/srijan/zeuton remain ONE lineage (empirically identical 720/720, 721/721 with ≥3-field overlap required); ibliss excluded from voting (basis undeclared). Unknown-lineage sources never vote. |
| V02 evidence class | Every group labelled `SECONDARY_PUBLISHED_DATA` or `TRANSACTION_TAPE_SECONDARY` — never exchange-certified. |
| V03 price basis | Every vote carries `basis`; only compatible `unadjusted`/`raw_unadjusted` bases combine. zeuton `adj_*` columns never used. CA ex-date evidence absent (P302) → `adjustment_basis` restriction retained. |
| V04 combined-candle validation | Decimal geometry: positive finite prices, high≥max(o,c,l), low≤min(o,c,l), integral volume, non-negative turnover, effective-dated identity (lifecycle master), VERIFIED_OPEN session. |
| V05 provenance | Every supporting vote binds artifact path + SHA-256 + symbol-date + lineage + basis. Full manifest: **728 source files hashed** (not partial). |
| V06 numeric integrity | Exact `Decimal` comparison at source precision; NaN/Infinity/invalid rejected; duplicate symbol-date observations → `CONFLICT` (no last-row-wins); lineage identity requires ≥3 overlapping fields. |
| V07 floorsheet restrictions | 12 restricted symbol-date pairs (duplicate contracts + amount-rounding exceptions): floorsheet volume/turnover/txn_count votes marked `RESTRICTED`, excluded from consensus. high/low unaffected. Floorsheet never votes open/close. |
| V08 versioned output | `p312_*` files + `p312_before_after_2026-12-01.json`; requests bind `proposed_values_sha256` + `evidence_sha256`. |
| V09 unresolved recovery | Only new independent evidence may fill remaining fields — none exists locally (P306 T07); no estimates substituted. |

## Before → after (field level, 9,464 rows)

| Field:status | V1 (PR #33) | V2 (P312) |
|---|---:|---:|
| open:CORRECTED | 1,094 | 1,094 |
| close:CORRECTED | 1,173 | 1,173 |
| high:CORRECTED | 1,352 | 1,352 |
| low:CORRECTED | 1,352 | 1,352 |
| volume:CORRECTED | 1,352 | 1,352 |
| turnover:CORRECTED | 1,222 | 1,222 |
| txn_count:UNRESOLVED | 1,352 | 1,340 + **12 NO_EVIDENCE** (restricted pairs) |

Field consensus counts are unchanged — the stricter gates affected **record-level validation**, not field consensus:

- **1,350 / 1,352** records → `VALIDATED_PARTIAL_CORRECTION`
- **2 / 1,352** records → `REJECTED_VALIDATION` (`low_above_open` impossible candle):
  - `P266-OHV-2016-09-25-JSLBB` — open 1584 (chukul+srijan) vs low 1615 (floorsheet+srijan): per-field consensus combines incompatible values; geometry check catches it.
  - `P266-OHV-2016-09-25-NGPL` — open 367 vs low 374, same pattern.
- All requests carry `completeness: PARTIAL_FIELD_CORRECTION` — txn_count is single-source everywhere, so **no record can become a complete OHLCV record**.

## Counts

- Correction requests: **1,352** (1,350 validated partial + 2 rejected)
- **Approved: 0 · Admitted: 0** — requests require `p150_authenticated_approval_and_release_gate`; no self-approval.
- Remaining unresolved: 258 open, 179 close, 130 turnover, 1,352 txn_count — externally blocked (no new independent local evidence; P306 T07 exhausted-search finding stands).

## Evidence files

- `evidence/p312_corrected_records_v2_batch_00..14_2026-12-01.csv`
- `evidence/p312_admission_requests_v2_batch_00..14_2026-12-01.json`
- `evidence/p312_correction_integrity_2026-12-01.json` (summary + 728-file SHA-256 manifest + lineage documentation)
- `evidence/p312_before_after_2026-12-01.json`
- `tools/p312_correction_integrity.py`, `test_p312_correction_integrity.py` (19 tests)
