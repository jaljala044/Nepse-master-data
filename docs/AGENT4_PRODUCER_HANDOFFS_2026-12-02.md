# Agent-4 Producer Handoffs — 2026-12-02

`admitted_records=0` everywhere. These are research-evidence contracts, not
admissions. Consumers must still pass their own independent review +
release gate (`tools/release_gate.py apply-records`, `p159.v1`).

## → Agent-1 (price-basis / OHLCV corrections)

- **291/291 pending candidates decided** for the `agent4_price_basis`
  component: `evidence/p_agent4_price_basis_decisions_2026-12-02.json`
  (binds Agent-6 package sha256 `d82c4621e8db2737f0b063714eed617788a58af8fb8e1bc7c3cb4af37947dc49`).
- Verdict: all legs raw → `PRICE_BASIS_CONSISTENT_RAW`; 222 carry
  `CA_FY_WINDOW_OVERLAP_EXDATE_UNVERIFIED` annotations (FY-label CA rows in
  window; ex-date evidence now partially available via T09 AGM
  bookCloseDates for the 77 cohort symbols).
- Consumption: join on `gap_id`+`field`; this artifact alone cannot promote
  — Agent-5 (dedup/rounding, turnover) and Agent-7 (chronology/close
  semantics, close) acceptances are still required per P314
  `load_dependency_acceptances()`.
- Restrictions unchanged: `txn_count` OPTIONAL_UNAVAILABLE; open-carry
  contested records remain Agent-7's call.

## → Agent-2 (adjustment factors / share counts)

- `tools/p_agent4_adjustment_engine.py`: factor engine for verified
  bonus/rights/split events; validated on the 3 curated events.
- CA event inventory: `evidence/p_agent4_ca_consolidated_events_2026-12-02.json`
  — 213 bonus + 3 rights + 259 cash declarations (FY2076-83, 77 symbols)
  + 453 AGM book-closure dates, all `DECLARED_UNATTESTED`.
- **Do not compute adjustment factors from these yet**: units of
  cashDividend/bonusShare/rightShare are source-native and unnormalized;
  factor eligibility requires per-security face value + verified effective
  date. Zeuton FY-label rows are `UNVERIFIED_SOURCE_ONLY`.
- For the 291 price-basis candidates: basis is consistent-raw, so floorsheet
  raw closes/turnovers need NO adjustment to compare with verified raw bars.

## → Agent-3 (lifecycle / identity)

- New CA-adjacent evidence: 453 AGM records with `agmDate`+`bookCloseDate`
  and 269 dividend declarations with `addedDate`/`expiryDate` +
  `applicationDocumentDetailsList` file refs (encryptedId/filePath/
  submittedDate) — usable for listing/AGM lifecycle corroboration.
- ISIN/faceValue/listingDate captured per record in
  `p_agent4_nepse_app_ca_records_2026-12-02.jsonl` (`security` block) —
  DECLARED_UNATTESTED, current-state objects only.
- HBL successor-share dependency: unchanged, remains yours; no merger
  evidence found in NEPSE application endpoints.
- NMB note (T07): contracts 201511292849125 / 201607043554369 are real
  counted trades outside OHLC scope — relevant if floorsheet-derived
  lifecycle/volume evidence is ever questioned.

## → Agent-7 (chronology / close semantics)

- T08 decisions confirm price basis is NOT the blocker for the 291
  candidates; residual close-field holds are yours
  (`contract_id_max_serial_empirical_chronology_unverified`, incl. the
  2016-09-25 open-carry session cluster).
- T07 evidence file documents the floorsheet-vs-OHLC scope distinction —
  useful precedent for transaction-scope vs bar-scope adjudication.

## → Agent-8 (release candidates)

- Corporate-action release candidates (all DECLARED_UNATTESTED, need
  independent review):
  - `evidence/p_agent4_ca_consolidated_events_2026-12-02.json`
  - `evidence/p_agent4_nepse_app_ca_records_2026-12-02.jsonl`
  - Raw payloads: `evidence/captures/p_agent4_nepse_app_ca_2026-12-02/`
    (154 files, sha256 in `fetch_ledger.jsonl`)
  - PDF extraction audit: `evidence/p_agent4_ca_pdf_extraction.jsonl`
    (2,780 dispositions) + `p_agent4_ca_events_extracted_2026-12-02.jsonl`
- Nothing here is release-ready; `admitted_records=0`.

## → ChatGPT Work (independent review)

- Reviewable evidence bundle: this doc + consolidated events JSON +
  acquisition ledger + T07/T08 decision JSONs + tools
  (`p_agent4_ca_pdf_extraction.py`, `p_agent4_ca_event_extract.py`,
  `p_agent4_nepse_app_ca_acquire.py`, `p_agent4_nepse_app_ca_normalize.py`,
  `p_agent4_ca_consolidate.py`, `p_agent4_price_basis_decisions.py`,
  `p_agent4_adjustment_engine.py`).
- Key judgment calls to verify: (a) T07 OHLC-scope-exclusion interpretation;
  (b) T08 consistent-raw verdicts; (c) dividend field unit ambiguity.
