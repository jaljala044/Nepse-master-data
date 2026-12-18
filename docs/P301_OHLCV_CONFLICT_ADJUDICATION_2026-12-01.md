# P301 — OHLCV conflict record-level adjudication (devin-owned P266 gaps)

Stamp: `2026-12-01` · Branch: `p301/ohlcv-conflict-adjudication` · Base: `p270/contract-exception-revalidation` + merge of `research/v301-master-admission` (P276–P295 chronology/CA research)

Research-only. `admitted_records=0`, `production_activation=false`.

## Task coverage

| Task | Execution |
|---|---|
| 01 ownership/selection | 1,352 `OHLCV_RECONCILIATION_CONFLICT` rows, `owner=devin`, `status=UNRESOLVED`, from `p266_gap_inventory_2015_2016_2026-12-01.csv`. P296–P300 chronology work reviewed (`p286_chronology_audit.json` in research; `p296/p300-chronology-gates` branch confirms contract IDs not chronological, 11,827 order-sensitive symbol-dates). No duplication of Agent-2/3/4, Gemini or ChatGPT lanes. |
| 02 classification | Field-level categories preserved per gap: `open` (1,123 price_mismatch), `close` semantics (129 `close_semantics_difference`), mixed multi-field, `volume`, `high`, `low`, `turnover` — original `gap_id`s retained. |
| 03 chronology | Recon v2 open/close derive from contract order; P286 audit proves contract IDs are **not** chronological and kaggle file order is unverified execution chronology. All open/close-involved conflicts → `CHRONOLOGY_UNRESOLVED` (HOLD retained). |
| 04 high/low/volume | Order-independent fields adjudicated against three independent values: recon v2 (floorsheet tape), verified chukul control, srijan ShareSansar-lineage OHLCV. |
| 05 secondary comparison | Local captures only (srijan staged daily OHLCV). Two genuinely independent sources (floorsheet-tape + ShareSansar-lineage) supporting the same value → `SECONDARY_CONSENSUS_*` verdicts; never represented as official verification. |
| 06 CA basis | P248 readiness = `NOT_READY` (no ex-date+ratio evidence chain; all adjustments HOLD). `ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE` recorded per gap; no factors fabricated. |
| 07 close semantics | `close_semantics_difference` (129) → `EXTERNAL_EVIDENCE_UNAVAILABLE` — last-trade vs official-close vs vendor-convention vs adjusted-close vs prev-close-carry cannot be distinguished without official close definition. |
| 08 rounding package | `p301_amount_rounding_decision_package_2026-12-01` — reuses P270's 204 reproduced rows (no re-verification). All diffs sub-unit (0.02–0.50); amounts consistent with integer/0.1 rounding of `qty*rate`; **no authoritative rounding rule → KEEP_QUARANTINED**. |
| 09 duplicate package | `p301_duplicate_contract_impact_2026-12-01` — noncanonical once-vs-twice comparison for the 173 reproduced duplicate contracts (qty/amount/txn deltas per symbol-date). `PRESERVE_ALL_ROWS`; no dedup applied. |
| 10 seller code | LBL `201502262500358` (2015-02-26) preserved as `BROKER_CODE_SYNTAX_FAIL`; no independent transaction source with broker codes found in P269 search; nothing inferred. |
| 11 outcome ledger | `p301_ohlcv_conflict_adjudication_2026-12-01.csv` — every gap has a supported disposition (below). |
| 12 review handoff | See "Independent review handoff" below. |
| 13 engineering/tests | `tools/p301_ohlcv_conflict_adjudication.py` + `test_p301_ohlcv_conflict_adjudication.py` (10 tests). Draft PR, exact-head CI required. |
| 14 continuous recovery | Executable portion of the 1,352 done; remaining devin-owned gaps are externally blocked (below). |

## Disposition results (1,352 gaps)

| Disposition | Count | Meaning |
|---|---:|---|
| `CHRONOLOGY_UNRESOLVED` | 1,208 | open/close (or mixed incl. open/close) conflicts; recon open/close unsound without verified execution chronology |
| `EXTERNAL_EVIDENCE_UNAVAILABLE` | 130 | 129 `close_semantics_difference` + 1 insufficient-source case; needs official close definition / third source |
| `INDEPENDENT_SECONDARY_CONSENSUS` | 14 | all conflicting fields order-independent AND floorsheet-tape + ShareSansar-lineage agree against chukul control |
| `INTERNALLY_RECONCILED` | 0 | (34 individual field verdicts were internally reconciled inside mixed gaps, but those gaps retain chronology HOLD) |
| `SOURCE_CONFLICT_UNRESOLVED` | 0 at gap level | field-level three-way disagreements exist inside chronology-held gaps |

Field-verdict totals: `CHRONOLOGY_UNRESOLVED` 1,375 · `SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN` 101 · `SECONDARY_CONSENSUS_CHUKUL_SRIJAN` 26 · `INTERNALLY_RECONCILED` 34.

## Independent review handoff (Task 12)

Evidence packages for independently reviewable corrections — **no self-approval**:

1. **Consensus package**: the 14 `INDEPENDENT_SECONDARY_CONSENSUS` gaps in `p301_ohlcv_conflict_adjudication_2026-12-01.csv` — each row carries `field_verdicts` JSON with recon/control/srijan values, source presence flags, chronology basis, and CA/identity notes. Rejection conditions: any of the three sources shown to share lineage, srijan row proven non-independent, or official control redefined.
2. **Rounding package**: `p301_amount_rounding_decision_package_2026-12-01.csv` — 204 rows with exact qty/rate/amount/recomputed-diff; rejection condition: authoritative NEPSE rounding rule contradicting integer/0.1 pattern, or official corrected floorsheet.
3. **Duplicate package**: `p301_duplicate_contract_impact_2026-12-01.csv` + `symbol_date_deltas` in the JSON — once-vs-twice qty/amount/txn deltas; rejection condition: authorized dedup policy plus proof the pair is a single economic contract.
4. **Chronology hold**: 1,208 gaps remain HOLD until verified execution chronology exists (P296 v3 marks only 129,600/593k symbol-dates `VERIFIED_CHRONOLOGY`; kaggle 2015–2016 is `FILE_ORDER_ONLY`).

## Remaining external dependencies

- Verified execution chronology for kaggle floorsheet sessions (open/close).
- Official NEPSE close-price semantics / daily summary for 2015–2016 (public four-control does not exist pre-2026).
- Corporate-action ex-date + ratio evidence (P248 NOT_READY).
- Authoritative amount-rounding rule and dedup policy.
- Independent release-gate signature.

`admitted_records=0` throughout; all unresolved records remain quarantined.
