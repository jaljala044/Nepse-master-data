# P127 — NEPSE official today-price feed + open-field root cause

Date: 2026-11-29

## Root cause confirmed (primary evidence)

`tools/nepse_official_field_resolution.py` joined all 1,329
exception-ledger keys against the pinned NEPSE `today-price` capture
(scanner repo `data/evidence/raw/nepse/price-volume-history/2026-11-29/`,
366 calendar days → 229 sessions with content, window
2025-11-27 → 2026-11-27, per-file SHA-256 in `capture-report.json`).

- 11 ledger keys fall inside the official window (the April-2026 set).
- **All 11 verdict `OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH`**: ledger
  high/low/close equal the exchange values exactly, and ledger `open`
  equals the exchange `previousDayClosePrice` exactly
  (`prev_close_verdict = MATCH_OFFICIAL` on 11/11).
- The exchange `openPrice` differs on every key (e.g. HRL ledger open
  685.5 vs official open 685.0; BGWT 740.0 vs 720.0).

**Conclusion**: the ledger's open field for these keys is populated with
the prior session's close, not the session open. The defect is a field
misassignment, not bad price data — high/low/close/volume are exchange-
confirmed. The official `openPrice` is the repair value, pending the
release gate.

## New candidate set: `nepse_official`

`tools/nepse_official_candidates.py` flattens all 366 pinned response
bodies into:

- `evidence/admission_source_nepse_official_2026-11-29.csv` — 78,565
  rows, canonical source extract (SHA-256 pinned in the sources
  fragment)
- `evidence/admission_candidates_nepse_official_2026-11-29.csv` —
  same rows in candidate schema; `source_record` indexes the source
  CSV; `provenance_ref = <response_sha256>:<symbol>`
- `evidence/admission_sources_extra_nepse_official_2026-11-29.json` —
  sources-manifest fragment (upstream commit `dd4ba898`, scanner repo)

`run_exception_admission.py` now merges `admission_sources_extra_*`
fragments into the sources manifest. Coverage: 480 distinct securityIds
(across the full NEPSE tape incl. non-equity instruments), 229 sessions.
Rows outside the 281-equity snapshot will tier-D on
`outside_current_equity_snapshot` — expected and fail-closed.

## Admission rerun

Full-universe rerun (exception_ledger + sharesansar + chukul +
nepse_official + repeats feed) executed against the extended calendar;
results recorded in `admission_tier_summary_2026-11-29.json` and the
regenerated release-gate request. `admitted` remains 0 pending
`evidence/release_gate_approval.json`.

## Follow-on evidence (same day, parallel session)

- `tools/official_archive_agreement.py`: 61,494 shared official↔archive
  keys; 60,916 identical on all OHLCV; **578 genuinely differ, 568
  concentrated in 2026-04** — the same prevClose-as-open signature
  extends beyond the 11 exception keys.
- `odd_lot_low_reconciliation`: excluding qty<10 floorsheet contracts
  reconciles 1,593/1,601 `floorsheet_low < chukul_low` misses — the low
  misses are odd-lot prints, not archive error (8 residuals listed).
- `evidence/open_field_repair_proposal_2026-11-29.csv`: proposed
  open-field corrections for the 11 in-window exception keys using
  official `openPrice`; `PROPOSED_REPAIR_PENDING_RELEASE_GATE`.

## Next 10 priority tasks

1. Human release-gate approval → first admitted set.
2. Reconcile `nepse_official` overlaps: official rows duplicating
   sharesansar/chukul keys on (security_id,date) now trip
   `duplicate_or_conflicting_business_key` → quantify and decide whether
   official-primary should supersede secondary archives for 2025-11+.
3. Backfill official today-price capture earlier than 2025-11-27
   (upstream endpoint window permitting) to extend primary coverage.
4. Apply the open-field repair candidate (official openPrice) to the 11
   exception keys as a proposed correction artifact — still gated.
5. ADBL/ALICL zeuton-vs-aabishkar2 first-date adjudication.
6. GBIME/SANIMA entity-continuity primary notice.
7. FAIL-72 exception keys: remaining single-source coverage gaps.
8. BGWT contract `2025072801025823` trade-type lookup.
9. 19 Nov 2026 floorsheet completeness diff vs 347-security row count.
10. Two-source consensus rerun folding in floorsheet-presence evidence
    (655 FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING gap keys).
