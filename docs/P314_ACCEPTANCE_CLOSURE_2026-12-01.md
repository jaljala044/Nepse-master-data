# P314 — Targeted P313 Acceptance Closure (issue #28)

Generated: 2026-12-01 · Branch: `p313/consolidated-correction` (PR #40) · Baseline: `d8e08138` + Agent-6 finalization `c75d5153`

`admitted_records=0` · `production_activation=false` · Canonical review package: `evidence/p314_acceptance_requests_2026-12-01.json` (`p314_acceptance_v1`, `p150.approval.v1`).

## What changed vs P313

P313 adopted all 291 Agent-6 candidates into `corrected_fields`. Agent-6's own finalized handoff (`agent6_final_handoff_v1.json`) states every candidate remains `RESEARCH_EVIDENCE_PENDING_INDEPENDENT_REVIEW` with dependencies owned by Agent-4 (price basis), Agent-5 (dedup/rounding) and Agent-7 (chronology/close semantics) — none independently accepted. **P314 demotes all 291 to `pending_dependency_candidates`**; nothing is discarded.

## Task results

| Task | Result |
|---|---|
| T01 Dependency states | 172 close → `HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS`; 119 turnover → `HOLD_DEDUP_AND_ROUNDING_VALIDATION`. Promotion requires an accepted dependency artifact binding the Agent-6 v1 package sha256 + exact gap_id/field **and covering every named owner** (Agent-4 price-basis, Agent-5 dedup, Agent-7 chronology) — `load_dependency_acceptances()` found **0** → **0 promoted**. Evidence preserved per-candidate. |
| T02 Provenance | Handoff manifest sha256s verified against actual CSVs. Loader rejects any candidate missing `source_file`/`source_sha256`/`source_binding`/`verification_status`/`requires`/`evidence_class` (+`match_kind` for turnover). Each pending candidate carries file path, SHA-256, dup-group/contract binding, match kind, CA dependency, Agent-7 flag. |
| T03 Request integrity | Requests now bind `security_id`, `conflicting_source_values` (dissenting group values), `release_gate_binding` — a P159 pointer (`kind=p159_record_admission_pointer`, `rule_version=p159.v1`, `record_sha256` via `tools/release_gate.py`) to `apply-records`. `verify_request_integrity()` rejects stale methodology, contract mismatch, nonzero admission, hash tampering, pending-candidate promotion without acceptance, unresolved fields in corrected set, and gate-binding mismatch. |
| T04 Duplicate protection | Strict `_put` loaders for P312 requests (exact 1,352 coverage), P312 field-status, and Agent-6 candidates (exact 291 coverage): identical duplicates idempotent, **conflicting duplicates raise `DuplicateConflict`**. |
| T05 Open-carry validated | JSLBB/NGPL 2016-09-25: published open 1584/367 == verified prior-session (2016-09-22) close 1584/367 in both srijan and chukul. Same-date prevalence: **srijan 131/131 symbols open==prior close** (systematic vendor carry that session); chukul published fully flat carried bars for both symbols. Classification `CONTESTED_SEMANTICS_VENDOR_OPEN_CARRY` retained with per-record evidence; applied only where geometry fails on open bounds — not generalized. |
| T06 Interface tests | 11 tests exercise loaders (conflicting dups, missing provenance, coverage), integrity verification (tampered values, promoted-without-acceptance, stale methodology, nonzero admission, unresolved smuggling, gate-binding), pending-state separation, open-carry scoping. |
| T07 Versioned package | `p314_acceptance_manifest` reports categories separately (below). |
| T08 Delivery | This doc + PR #40 update; Agent-2 contract below. |

## Agent-4 price-basis enforcement

All 291 pending candidates carry `ca_dependency=AGENT4_PRICE_BASIS_REVIEW (p301 ca_basis=UNRESOLVED_NO_EXDATE_EVIDENCE)`, now surfaced as `price_basis_restriction` on every pending candidate. `load_dependency_acceptances()` only counts an artifact whose `owners_accepted`/`dependency_owners` covers **every** owner for that dependency state — a chronology-only or dedup-only acceptance can never promote a candidate. `verify_request_integrity()` rejects pending candidates lacking the restriction. The 7,543 consensus-corrected fields and all P307/P312/P313/Agent-6 evidence versions are preserved unmodified.

## Agent-3 admission coordination

Requests bind the existing authenticated path unchanged: `release_gate_binding` → `tools/release_gate.py apply-records` (P159 per-record approvals, `p159.v1`) under `p150.approval.v1`. Agent-3's latest work (PR #43 `agent3/p165-identity-recovery`) is identity-domain (ISIN/listing/lifecycle) and explicitly scopes OHLCV tiers as unaffected — no OHLCV dependency acceptance issued; no contract conflict. No self-approval path exists.

## Acceptance counts

| Category | Count |
|---|---:|
| Requests / validated partial updates | 1,352 / 1,352 |
| Rejected records | 0 |
| **Validated complete candles** | **0** |
| Consensus-corrected fields (P312 lineage) | 7,543 |
| Pending dependency candidates | **291** (172 close + 119 turnover) |
| Promoted candidate fields | 0 |
| Open withheld (contested semantics) | 2 |
| Approved fields / records | 0 / 0 |
| **Admitted records** | **0** |

Field outcomes: CORRECTED 7,543 · PENDING_DEPENDENCY 291 · UNRESOLVED 276 (258 open + 7 close + 11 turnover) · OPTIONAL_UNAVAILABLE 1,352 (txn_count) · OPEN_WITHHELD_CONTESTED_SEMANTICS 2.

## Agent-2 restricted consumption contract

- Consume **only** `corrected_fields` from `p314_acceptance_requests_2026-12-01.json` as atomic per-record partial updates; never merge pending candidates, never treat any record as a complete candle (`completeness=PARTIAL_FIELD_CORRECTION` enforced).
- `txn_count` is `OPTIONAL_UNAVAILABLE` — absent from canonical schema; do not require it.
- `pending_dependency_candidates` are research evidence only; consumption requires the named dependency owner's independent acceptance artifact.
- Verify each request via `tools/p314_acceptance_closure.py::verify_request_integrity()` before use; admission only through `tools/release_gate.py apply-records` with per-record human approval — no self-approval path exists.

## Changed files

- `tools/p314_acceptance_closure.py`, `test_p314_acceptance_closure.py`, `docs/P314_ACCEPTANCE_CLOSURE_2026-12-01.md`
- `evidence/p314_acceptance_requests_2026-12-01.json`, `p314_acceptance_manifest_2026-12-01.json`, `p314_field_outcomes_2026-12-01.csv`
- Merge of `origin/agent6/ohlcv-evidence-recovery` @ `c75d5153` (Agent-6 v1 handoff + Decimal-exact evidence; Agent-6 files preserved)
