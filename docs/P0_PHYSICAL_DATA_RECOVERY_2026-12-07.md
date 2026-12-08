# P0 Physical Data Recovery — verification receipt (Agent 6, 2026-12-07)

Machine-readable record: `evidence/agent6_p0_physical_data_recovery_2026-12-07.json`.

## Verified locally
- 28 GB staging archive accessible read-only at
  `/Volumes/Untitled 2/NEPSE RAW DATA/_NEPSE_ARCHIVE_STAGING_20261207`
  (6 extracted `NEPSE DATA-20261124T112850Z-1-00{1..6}` trees + source zips).
- 27-date / 161,652-row bundle **identified**: qramkrishna secondary
  Drive-mirror extracts; PR #617 matrix column `kaggle_qramkrishna_rows`
  sums to exactly 161,652 across 27 nonzero dates; archive SHA-256 pin
  `adc938ab6f5fb0d359d2edf17c97eed5ff3157dd7b9b10761797daa364800bba`.
- Control reconciliation (recomputed from the PR #617 matrix): the
  161,652 secondary rows **under-count** the independent daily-summary
  controls (168,999 contracts) — net **−7,347 contracts / −7,221,502
  shares / −NPR 1,474,184,622**; all 27 dates `HOLD_CONTROL_MISMATCH`,
  lineage `INDEPENDENT_LINEAGE_UNVERIFIED`. Exact missing transaction
  identities remain BLOCKED_EXTERNAL (per-date extracts not local).
- Four unavailable dates (2019-09-12, 2020-07-26, 2020-08-26, 2020-08-30):
  absent from the kaggle `NEPSE_data` archive (2,678-entry zip listing
  verified), header-only (61-byte, sha256 `b2e6aa3a…`) in the pinned
  rajeevpaudel archive, zero qramkrishna rows in the matrix; srijan
  daily bars prove the sessions traded → tape genuinely unavailable.
- 2016-09-04: four byte-identical copies (sha256 `5e884cf2…`), 8,972
  transaction rows parsed via `csv.DictReader`; **zero rows for
  NGBBL/RMFL/TDBL** → the 80 residual transactions are confirmed absent
  from this lineage.

## BLOCKED_EXTERNAL (not present on authorized storage)
- qramkrishna per-date extract files (161,652 rows) — external agent's
  working files, not redistributed.
- Secondary archive that yielded 30/110 of the 2016-09-04 residual.
- Agent-12 reconciliation bundle; Agent-10 runtime qualification
  transfer archive.
- Publication timestamps: no source carries them; zip mtimes are
  packaging dates only.

## Method note
All CSVs parsed with `csv.DictReader` against validated headers
(kaggle: `#,Transact. No.,Symbol,Buyer,Seller,Quantity,Rate,Amount,Date`;
rajeevpaudel: `date,transaction_no,symbol,buyer,seller,quantity,rate,amount`).
No positional `cut` parsing. Sources kept read-only.

`admitted_records=0`; production HOLD; AI/BUY DISABLED; $0.
