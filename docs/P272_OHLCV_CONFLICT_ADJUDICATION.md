# P272 — OHLCV Reconciliation Conflict Adjudication

Generated: 2026-12-01T18:55:28+00:00

Issue #24 scope: all 1,352 P266 `OHLCV_RECONCILIATION_CONFLICT` gap IDs, joined exactly once to committed P240/P226/P213/verified-control/identity evidence plus optional srijan staging secondary source.

## Disposition counts (sum = 1,352)

| Disposition | Rows |
|---|---|
| DUPLICATE_OR_MISSING_SOURCE_RECORD | 0 |
| SOURCE_LINEAGE_NOT_INDEPENDENT | 0 |
| DATE_OR_SYMBOL_KEY_MISMATCH | 0 |
| RESOLVED_BY_EXISTING_VERIFIED_EVIDENCE | 0 |
| CLOSE_SEMANTICS_UNRESOLVED | 130 |
| VOLUME_OR_TURNOVER_CONFLICT | 10 |
| CORPORATE_ACTION_OR_PRICE_BASIS_REVIEW | 0 |
| SOURCE_VALUE_DIFFERENCE | 1212 |
| UNRESOLVED_INSUFFICIENT_EVIDENCE | 0 |

## Conflict classes

| Class | Rows |
|---|---|
| close_semantics_difference | 130 |
| mixed_mismatch | 55 |
| price_mismatch | 1157 |
| volume_mismatch | 10 |

## High-priority clusters (top dates/symbols)

- top dates: 2016-09-25(18), 2016-05-12(12), 2016-05-26(12), 2016-06-01(11), 2016-06-19(11), 2016-08-01(11), 2015-12-29(10), 2016-03-28(10), 2016-05-02(10), 2016-05-19(10)
- top symbols: NBL(145), SHPC(124), AHPC(122), LLBS(113), SKBBL(109), KMCDB(103), NLG(102), FMDBL(89), API(82), NMB(70)

## Inputs (SHA-256)

- `p266_csv`: `cdcec98eeff7f5ac…`
- `p240_csv`: `ca6b5e63996606f7…`
- `p226_csv`: `7ac8561a48e648cf…`
- `identity_csv`: `78d92c65705aa1c4…`

**Historical input-lineage limitation:** the preserved 2026-12-01 historical run hashes only the four inputs listed above (P266, P240, P226, and the identity master). Its P213 reconstruction files, verified Srijan daily inputs, and P248 corporate-action readiness input have no historical SHA-256 binding, and their capture times are unknown. No original consumed-source manifest for that historical run is available. The versioned consumed-source manifest and completion checks described below apply only to future versioned publications; they do not retroactively establish which bytes or capture times the historical run used. Do not substitute hashes of current files for missing historical provenance.

## Constraints

- no source auto-selected; no values interpolated or fabricated
- secondary (srijan/ShareSansar) consensus recorded as annotation only — never independent verification
- same-lineage mirrors are not independent corroboration
- CA readiness NOT_READY (P248): all adjustments HOLD
- unresolved rows remain unresolved; missing evidence is not neutral

`admitted_records=0`; `production_activation=false`.


## Versioned rerun and publication integrity

The versioned runner publishes a fresh output directory outside both the source repository and the supplied archive root. It writes the CSV, JSON, report, and completion manifest into a temporary sibling directory, hashes the completed outputs, writes the manifest last, and atomically renames the directory into place. Existing directories and historical evidence files are never overwritten.

The completion manifest binds the run ID, consumed-source manifest digest, and byte size/SHA-256 of each published output. The versioned validator checks those hashes, recomputes the consumed-source manifest digest, verifies each row's exact date-specific source references against that manifest, checks CSV/JSON row parity, and rejects malformed or incomplete manifests. The legacy validator remains compatible with the preserved historical CSV.

Regression coverage includes missing/null source hashes, incomplete publication, output tampering, incorrect row references, malformed manifests, and output-path isolation. These checks are structural tooling safeguards only; they do not establish source capture timestamps, independent lineage, or canonical admission.
