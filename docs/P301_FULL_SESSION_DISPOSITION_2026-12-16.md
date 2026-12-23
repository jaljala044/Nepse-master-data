# P301 — Complete expected-session disposition ledger

**Generated:** 2026-12-16  
**Baseline commit:** `64df8c6f5dc46e1542509661175e93cbd574ea3e` (P316/P320 chronology integration)

## Reconciled denominator

| Measure | Count |
|---|---:|
| Expected open sessions | 3,576 |
| Expected sessions with P296 output | 2,635 |
| Expected sessions missing P296 output | 941 |
| Missing dates with a floorsheet path | 172 |
| Missing dates with daily bars only | 769 |
| P296 output dates outside expected calendar | 9 |
| Total P296 output files | 2,644 |

The date sets reconcile exactly: 2,635 + 941 = 3,576. The 9 extra dates are kept in a separate ledger.

## Dispositions

- `RECON_OUTPUT_PRESENT` — a committed P296 output file exists. Its Git blob SHA-1 and byte length are pinned. Open/close eligibility is still determined by row-level P296/F02 chronology status; file presence does not imply eligibility or admission.
- `MISSING_RECON_OUTPUT_FLOORSHEET_PATH_INDICATED` — 172 expected dates are listed in the committed missing-session ledger with Kaggle, Rajeev Paudel, or Chukul floorsheet path references, but have no P296 reconstruction output. The referenced private raw files are not verified by this ledger; these are path-indicated reconstruction-skip candidates, not verified source-present dates or no-trade dates.
- `MISSING_RECON_OUTPUT_DAILY_BAR_PATH_INDICATED` — 769 expected dates are listed with daily OHLCV path references but no transaction-tape path and no P296 reconstruction output. The referenced private raw files are not verified by this ledger; open/close chronology remains unresolved.
- `EXTRA_RECON_DATE_REVIEW_REQUIRED` — 9 P296 output dates fall outside the expected-open calendar and remain separately accounted for; no silent deletion or denominator expansion.

## Evidence pins

Input artifacts are pinned in `evidence/p301_full_session_disposition_2026-12-16.json` by exact Git blob SHA-1. P296 output files are pinned individually by Git blob SHA-1 and byte length in the full session CSV. The existing P301 missing-session ledger is reused without repeating P267/P269 archive collection.

## Validator execution safety

The P301 validator uses Python assertions for evidence integrity checks. Python disables assertions under `-O` and `-OO`; the validator now explicitly refuses optimized execution rather than allowing those checks to disappear. Run it with ordinary `python3` execution.

## Important evidence limitation

The 941 missing-date source paths refer to private `data/staging` files. Those raw files are not committed in this branch, so raw SHA-256 and raw symbol coverage are deliberately recorded as unavailable rather than invented. The lineage labels are path-indicated only, not independently verified. This ledger proves date-level source-path presence and missing-output classification, not raw-byte integrity or complete source symbol coverage.

No missing date is classified as `NO_TRADE_SUPPORTED`. Missing output or a daily-bars-only source is not evidence of zero trades. All records remain research-only: `admitted_records=0`, `production_activation=false`.
