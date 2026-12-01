# P267 — Local archive recovery, 2015–2016

**Status: PARTIAL; admitted_records=0.** Baseline P266 PR #9 at `dd0dadf56e6625c30e38b428ce724234d5de6e14`.

## Concurrency and repository inspection
- P266 PR #9 remains open, draft, unmerged.
- No open P267 PR, P267 branch, or comments on tracking issue #12 were visible before this branch was created.
- Reused P266 and existing P131/P157/P213 evidence; no overlapping P267 deliverable found.
- Recovery branch is based on P266 head.

## Results
| Disposition | Dates | Interpretation |
|---|---:|---|
| PARTIAL | 6 | Two committed manifests agree on raw path/hash/size/rows; P213 derived reconstruction exists; raw bytes unavailable for independent re-hash |
| NOT_FOUND | 7 | No entry in either committed floorsheet manifest |
| RECOVERED | 0 | No raw candidate byte-verified in this run |
| Admitted | 0 | No canonical admission |

### Six 2015 SESSION_NO_BARS dates
| Date | Manifest rows = P213 transactions | Symbols | Shares |
|---|---:|---:|---:|
| 2015-02-18 | 2,348 | 150 | 708,438 |
| 2015-02-26 | 1,480 | 134 | 644,991 |
| 2015-05-25 | 677 | 49 | 153,472 |
| 2015-07-26 | 769 | 111 | 1,695,024 |
| 2015-12-06 | 2,790 | 112 | 487,580 |
| 2015-12-27 | 3,628 | 123 | 1,156,158 |

For each date, the historical manifest and P131 file-hash manifest agree on the exact staged file path, SHA-256, bytes and row count. P213 derived files report `bad_rows=0`, `missing_fields={}`, source `kaggle`, lineage `merolagani_csv`, ordering `VERIFIED_CONTRACT_ORDER`. These are the same lineage, not independent corroboration. The old P157 "sessions_missing_all_bars" classification is therefore an OHLCV coverage gap, not proof that no transaction-derived data exists. Do not update canonical classifications until raw files are rehashed and reviewed.

### Seven FS_DATE_MISSING dates
`2015-06-01`, `2016-02-21`, `2016-04-05`, `2016-08-08`, `2016-08-09`, `2016-08-10`, `2016-11-30`.

No candidate rows exist for these dates in either committed manifest. This is NOT_FOUND_IN_COMMITTED_MANIFESTS, not proof that no unmounted local archive or permitted external source exists. 2016-04-05 also has the separate SKDBL/SAPDBL identity/OHLC conflict.

## Limitation and required follow-up
The P266 Git tree contains no `data/staging/` raw files; only the manifests reference those paths. This connected execution can inspect committed manifests and P213 outputs but cannot open or independently re-hash the original staged CSV bytes. Therefore all six candidates remain PARTIAL, not RECOVERED. An agent with the actual archive mount must verify exact raw bytes, schema, dates, contract uniqueness/arithmetic, symbol coverage and reconciliation. For the seven NOT_FOUND dates, search local agent workspaces/mirrors before permitted public-source research.

No raw files were modified or recollected. No interpolation, estimates, canonical admission, or independent lineage claims.

Artifacts: CSV/JSON candidate ledger, validator and tests in this branch. The validator is a schema/reproducibility check only; it does not substitute for raw-byte validation.
