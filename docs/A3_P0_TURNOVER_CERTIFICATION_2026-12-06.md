# A3 P0 — Turnover Certification Evidence — 2026-12-06

Branch: `agent3/p0-turnover-certification` (base `agent8/l4-canonical-release-integration` @ `eada8daa7`)
Generation under test: `rel-2026-12-05a` (staging bundle, `admitted_records=0`, `eligible_records=0`)
Sidecar: `certification/canonical_record_turnover_2026-12-05a.csv` — 83,534 rows, sha256 `ff57874997d26c158c0ca7be00ed75fa25de27d7747978106b47988f903b01f1`
Ledger: `certification/canonical_record_certification_2026-12-05a.csv` — 211,311 rows

## T01 — 83,534 sidecar records vs original evidence: VERIFIED

`tools/verify_turnover_sidecar.py --stamp 2026-12-05a --gen releases/generations/rel-2026-12-05a`
executed by Agent-3 (read-only, stdout evidence):

- `values_checked=83,534`, `bad_values=0`, `bad_source_hash=0`
- `bijection_ok=true` — sidecar keys == ledger `SOURCE_TURNOVER_PRESENT_NOT_CARRIED` exactly
- `duplicate_join_keys=0`, `fabricated_for_missing=0` (127,777 MISSING absent by design)
- Every value re-derived Decimal-exact from hash-verified staged source bytes via `provenance_ref -> payload sha256 -> staged bytes`; independent parser, no `canonical_release` reuse.

## T02 — 8,947 exact-agreement records: VERIFIED (two independent checks)

1. `tools/verify_turnover_corroboration.py` on the 05a sidecar: `joined_exact=8,947`, `mismatched=0`, `missing_key=0`, `non_exact_verdicts=0`, `duplicate_keys=0/0`; corroboration artifact sha256 `161b91f9…fccce` matches handoff declaration.
2. Agent-3's own join (no Agent-8 code): all 8,947 rows join uniquely, `verdict=EXACT_AGREE`, and `sidecar == official_turnover == agent8_source_turnover` Decimal-exact triple match; strict subset of sidecar. **0 problems.**

## T03 — 74,587 single-source records: CORROBORATED 99.99%

New independent floorsheet index built by `tools/a3_turnover_floorsheet_index.py` — per-(symbol,date) Decimal turnover sums from three transaction-level sources (never blended):

| source | files read | index rows | sha256 (jsonl) |
|---|---|---|---|
| kaggle `nepse_historical_floorsheet` (2015→2026-04) | 2,390 | 180,136 | `e4316a91…ad152` |
| hf `hf_floorsheet` (2024-01→2026-08) | 460 | 79,048 | `327bb39b…ad7fb` |
| chukul `chukul_floorsheet/bydate` (2023-01→) | 746 | 119,940 | `359788bb…2796` |

Overlay result (`turnover_evidence_overlay_2026-12-05a.csv`, sha256 `4c5e84ec…09b9a`):

| status | count | meaning |
|---|---|---|
| CORROBORATED_OFFICIAL | 8,947 | P341 EXACT_AGREE |
| CORROBORATED_FLOORSHEET | 74,577 | ≥1 independent floorsheet source Decimal-exact vs sidecar |
| ROUNDING_VARIANCE | 8 | all present sources mutually consistent, \|Δ\|<1.0 (per-transaction paisa rounding) — review, not agreement |
| FLOORSHEET_CONFLICT | 2 | genuine disagreement — Agent-8 adjudication |
| MISSING | 127,777 | absent by design, never zero-filled |
| SINGLE_SOURCE | 0 | — |

Multi-source agreement detail for CORROBORATED_FLOORSHEET: 55,793 keys corroborated by all three sources, 15,468 by chukul+hf, remainder by pairs/singles — every agreeing key has ≥1 exact Decimal match.

### The 10 flagged records resolved to 2 real conflicts + 8 rounding variances

- **ROUNDING_VARIANCE (8)**: AKPL 2025-07-23, API 2025-06-08, BHL 2025-04-15, CHDC 2025-07-08, LBBL 2025-07-28, NRN 2025-06-03, SHIVM 2025-07-27, SHIVM 2025-08-12 — all three floorsheet sources agree with each other to the paisa; sidecar differs by ≤0.4 (exchange rounding convention). Not exact agreement — flagged, not promoted.
- **FLOORSHEET_CONFLICT (2)**:
  - `APHL 2026-07-29`: sidecar 14,950,505.7 vs chukul+hf 15,009,935.7 (Δ59,430, ~0.4%) — genuine discrepancy, possible floorsheet trade-type omission; kaggle absent that date.
  - `HRL 2025-07-30`: sidecar 1,321,218,195 vs kaggle+chukul 1,321,218,195.2 (rounding) but hf 1,320,476,826.2 with 11 fewer rows — hf coverage gap that day.

## T04 — 127,777 SOURCE_TURNOVER_MISSING: partial recovery evidence

Floorsheet coverage of missing keys (overlay `floorsheet_sources`/`floorsheet_detail`):

| coverage | records | disposition |
|---|---|---|
| no floorsheet coverage | 3,143 | unrecoverable from current sources |
| single-source only | 88,560 | weaker evidence — NOT promoted (mostly kaggle-only pre-2023) |
| ≥2 sources, exact mutual agreement | **34,362** | `floorsheet_candidate` populated — candidate evidence for Agent-8 adjudication |
| ≥2 sources, conflicting | 1,712 | no candidate — adjudication required |

Conflict decomposition (1,712): 1,434 chukul-vs-kaggle disagreements concentrated 2023 (consistent with known chukul predecessor-symbol contamination, e.g. NIMB P137); 278 chukul+hf-vs-kaggle in 2024-01→2026-03 (kaggle floorsheet defects — known HLBSL omission class / row gaps). In the 278 cases two independent sources agree against kaggle but the overlay stays candidate-free — fail-closed on any conflict.

**Nothing was admitted, promoted or zero-filled.** `floorsheet_candidate` is evidence for Agent-8's successor-generation adjudication only; single-source values remain single-source.

## T05 — propagation implemented

`tools/a3_turnover_propagation.py` emits the per-record overlay above: status per canonical record bound to source digests, ledger dimension preserved verbatim, corroboration sources and floorsheet detail recorded. It enforces unique ledger keys and exact ledger/sidecar bijection, rechecks ledger/sidecar/corroboration input digests after reading, and atomically publishes the overlay and summary with a completion manifest last. The overlay preserves Agent-8's legacy `floorsheet_detail` serialization (`source=value`) and adds a separate `floorsheet_verdicts` column containing each source's `EXACT_AGREE`, `ROUNDING_VARIANCE`, or `CONFLICT` verdict. Rows without a sidecar comparison are labelled `NO_SIDECAR_COMPARISON`. These verdicts remain visible even when official corroboration determines the overall status. No record admission or production activation is implied.

## T06 — adversarial tests

`test_a3_turnover_certification.py` — **43 test cases across the turnover propagation and floorsheet-index gates**: duplicate sidecar/corroboration/floorsheet keys rejected; non-decimal/NaN/Infinity rejected; non-EXACT_AGREE verdicts rejected; unknown floorsheet source rejected; bijection violation → `BIJECTION_VIOLATION`; missing → `MISSING` with empty value; candidate only on ≥2-source exact agreement; rounding variance requires mutual consistency and |Δ|<1; conflicts never promote; sidecar orphans surfaced.



The floorsheet indexer now fails the run when a source file is malformed or unreadable instead of silently treating it as absent. Chukul JSON must parse as a list of symbol records; fractional JSON numbers are parsed directly as `Decimal`. Any invalid transaction amount taints that symbol's aggregate, including a symbol for which every amount is invalid. Index output is written to a same-directory temporary file and atomically replaced only after every requested source file has been processed successfully; a failed run preserves any previous output. The output path is rejected if it would overwrite the sidecar, ledger, or anything inside the read-only staging tree.

## T07 — Agent-8 coordination

Handoff items for `agent8/l4-canonical-release-integration`:
1. Bind `turnover_evidence_overlay_2026-12-05a.csv` (sha256 `4c5e84ec…09b9a`) or regenerate via `tools/a3_turnover_propagation.py`.
2. Adjudicate: 2 FLOORSHEET_CONFLICT, 8 ROUNDING_VARIANCE, 34,362 floorsheet candidates, 1,712 missing-record source conflicts, 88,560 single-source, 3,143 uncovered.
3. G04 gap-fill (1,426 rows, 2026-11-30→12-03) remains RESEARCH_ONLY outside the canonical population — unchanged.

## Reproduction

Prerequisite: restore the hash-bound generation `releases/generations/rel-2026-12-05a` and its authorized source bytes before verification — `verify_turnover_sidecar.py` reads each record's `provenance_ref -> canonical/*.csv` mapping from that directory, and the committed certification CSVs do not contain it.

```
python3 tools/verify_turnover_sidecar.py --stamp 2026-12-05a \
    --gen releases/generations/rel-2026-12-05a
python3 tools/verify_turnover_corroboration.py \
    --sidecar evidence/canonical_record_turnover_2026-12-05a.csv \
    --corroboration evidence/p341_agent8_turnover_corroboration_2026-12-03.csv \
    --expected-sha256 161b91f94679669edf6548cd55d3c1b6bfa3978615156d1ac8af3238371fccce
python3 tools/a3_turnover_floorsheet_index.py --staging <staging> \
    --sidecar evidence/canonical_record_turnover_2026-12-05a.csv \
    --ledger evidence/canonical_record_certification_2026-12-05a.csv \
    --source {kaggle|hf|chukul} --out evidence/a3_p0_turnover/floorsheet_index_<src>.jsonl
python3 tools/a3_turnover_propagation.py --ledger ... --sidecar ... \
    --corroboration ... --fs-index <3 jsonl> \
    --fs-index-sha256 <kaggle digest> --fs-index-sha256 <hf digest> \
    --fs-index-sha256 <chukul digest> --out ... --summary ...
python3 -m unittest test_a3_turnover_certification   # 22 tests
```

Index JSONLs (38MB) are regenerable from `data/staging` via the tool; sha256 manifest above. Each `--fs-index` file must be paired with its declared `--fs-index-sha256` digest (same order); the overlay summary records the verified per-file digests. `admitted_records=0`, production AI DISABLED, $0 expenditure.
