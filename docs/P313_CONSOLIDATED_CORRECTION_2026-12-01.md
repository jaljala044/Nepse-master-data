# P313 — Consolidated Correction Package and Review Handoff (issue #28)

Generated: 2026-12-01 · Branch: `p313/consolidated-correction` · Base: PR #39 (`6fe7fa0c`) + merged `origin/agent6/ohlcv-evidence-recovery` (`dbada5e8`)

`admitted_records=0` · `production_activation=false` · One versioned review package: `evidence/p313_consolidated_requests_2026-12-01.json` (`p313_consolidated_v1`, `p150.approval.v1` contract).

## Task results

| Task | Result |
|---|---|
| T01 Consolidate | P312 v2 is the canonical package (superset of P308/P309's 14-gap staging). Manifest maps all 16 P309 staged fields 1:1 to gap_id+field — no duplicate requests. P309's 6 proposed values match P312 consensus exactly; its 10 blocked fields carried dissenting control values and are correctly not adopted (P313 proposes the P306-consensus values). |
| T02 Rejected candles | JSLBB/NGPL 2016-09-25 resolved by evidence, not modification: published `open` equals prior-session close on both records (documented vendor open-carry artifact, cf. zeuton ATO open-carry); floorsheet `first_rate` chronology unverified (P286). **Open withheld as `CONTESTED_SEMANTICS_VENDOR_OPEN_CARRY`**; remaining consensus fields re-validate cleanly → both now `VALIDATED_PARTIAL_CORRECTION`. No values changed. |
| T03 txn_count | **OPTIONAL** — canonical `verified/ohlcv/daily` schema has no `txn_count` column. Retained as `optional_unavailable_fields` on every request; non-blocking. Policy unchanged (no owner authorization to change it). |
| T04 Agent-6 evidence | Merged `dbada5e8`; independently spot-verified derivations on raw floorsheet (AHPC 2015-04-22 max-Transact.No rate=350 ✓; AHPC 2015-01-29 dedup turnover=4,694,299 ✓ vs all-rows 4,897,549). Adopted **172 close + 119 turnover** candidates for still-unresolved fields only, each carrying methodology + caveat flags. |
| T05 Agent-7 remediation | PR #36 (`p316/p320-reconstruction-integrity`, chronology-integrated rebuild 127,947 oc-eligible) has **no independent acceptance** → NOT consumed. Recalculation deferred until accepted. |
| T06 Partial safety | Every request is `atomic_record_update` with `PARTIAL_FIELD_CORRECTION`; unresolved fields can never appear in `corrected_fields`; all 1,352 re-validated through Decimal geometry + identity + session gates. |
| T07 Gate integration | Requests bind `proposed_values_sha256` + `evidence_sha256` + `methodology_version` + `p150.approval.v1`; `verify_request_integrity()` rejects stale versions, tampered values, nonzero admissions. |
| T08 Downstream handoff | See "Agent-2 handoff" below. |
| T09 Tests | `test_p313_consolidation.py` — 9 tests: duplicate-request rejection, stale/tampered approval rejection, incomplete-candle restrictions, Agent-6 adoption counts, open-withholding. |
| T10 Delivery | Counts below; commit/PR/CI in delivery section. |

## Final counts (1,352 records)

| Metric | Count |
|---|---:|
| Correction requests (atomic, partial) | 1,352 |
| **Validated partial corrections** | **1,352** |
| Rejected records | 0 |
| Fields corrected — open | 1,094 |
| Fields corrected — high | 1,352 |
| Fields corrected — low | 1,352 |
| Fields corrected — close | **1,345** (1,173 P312 + 172 Agent-6) |
| Fields corrected — volume | 1,352 |
| Fields corrected — turnover | **1,341** (1,222 P312 + 119 Agent-6) |
| Fields corrected — txn_count | 0 (optional, unavailable) |
| Open withheld (contested semantics) | 2 |
| **Approved** | **0** |
| **Admitted** | **0** |

Remaining unresolved: 258 open (257 chronology-blocked + contested semantics), 7 close, 11 turnover, 1,352 txn_count (optional). All require independent evidence or reviewer decision.

## Agent-2 handoff (T08)

- **Contract**: `p313_consolidated_requests_2026-12-01.json` — per-record atomic field sets with `corrected_fields` (final values), `unresolved_fields`, `optional_unavailable_fields`, `validation` (geometry/identity/session), per-field `evidence` (provenance/methodology/caveats), `proposed_values_sha256`, `evidence_sha256`, `approval_contract=p150.approval.v1`, `methodology_version=p313_consolidated_v1`.
- **Restrictions**: `PARTIAL_FIELD_CORRECTION` only — never complete candles; `txn_count` optional-unavailable; Agent-6 close candidates carry `contract_id_max_serial_empirical` caveat (P286 chronology unverified) — reviewer must adjudicate; open-carry contested fields withheld.
- **Verification**: `tools/p313_consolidation.py::verify_request_integrity(request)` — recompute hashes, check methodology version, reject nonzero `admitted_records`. Approval requires independent authority per `docs/P150_AGENT2_HMAC_APPROVAL_HANDOFF_2026-12-01.md`.
- **Data-quality metadata**: `p313_consolidation_manifest_2026-12-01.json` (supersedure map, adoption counts, policy notes), `p313_field_outcomes_2026-12-01.csv` (per-field final status).

## Changed files

- `tools/p313_consolidation.py`, `test_p313_consolidation.py`, `docs/P313_CONSOLIDATED_CORRECTION_2026-12-01.md`
- `evidence/p313_consolidated_requests_2026-12-01.json`, `p313_consolidation_manifest_2026-12-01.json`, `p313_field_outcomes_2026-12-01.csv`
- Merge of `origin/agent6/ohlcv-evidence-recovery` (Agent-6 tool + evidence preserved)
