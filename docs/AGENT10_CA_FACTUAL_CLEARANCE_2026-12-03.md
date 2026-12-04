# Agent 10 — Final CA Factual Clearance (2026-12-03)

Branch `agent10/ca-factual-clearance` (on top of PR #88 @ `bab4c5bf`).
Upstream consumed: Agent 4 @ `c27f02ab` — unit verification
(203 filings / 50 symbols, direct-percent **and** x100
shares-per-share hypotheses), case verification notes
(NIMB / KLBSL-MATRI / GMFIL), app-CA OCR index.

Tool: `tools/agent10_ca_clearance.py` (reuses
`agent10_ca_final_adjudication` payload/sha/OCR machinery; no OCR
duplication — reads Agent 4's committed OCR text only).

## Method (vs prior generic matching)

- **Event-specific unit verification** replaces generic percent
  matching. For each declared `cashDividend` / `bonusShare` /
  `rightShare` the tool tests the value as a direct percent and
  (bonus only) as x100 shares-per-share, against percentages
  extracted from hash-bound notice OCR. Agent 4's
  `unit_verification` verdicts take precedence where present;
  Agent 10's own extraction is the fallback for filings outside
  the 203-filing set.
- **Security identity**: notice OCR-register symbol vs event
  symbol — **0 mismatches** across all events.
- **Fiscal period**: `fy` year vs `added_date` — 0 implausible.
- **Approval status**: all filings remain `DECLARED_UNATTESTED`.
  OCR lines evidencing AGM/board language are captured per event
  (`approval_language`) but never constitute attestation.
- **Book-close / effective dates**: keyword evidence captured per
  event (`book_close_mentioned`, `effective_mentioned`,
  `n_dates_extracted`).

## Results — 901 triggering events / 667 records

| Event tier | Events | Records (best) |
|---|---|---|
| VERIFIED_DISTRIBUTION_EVENT | 27 | 27 |
| PARTIALLY_CORROBORATED_EVENT | 179 | 148 |
| PENDING_OCR_EVENT | 618 | 437 |
| ZERO_DISTRIBUTION_EVENT | 77 | 55 |
| NO_PAYLOAD_EVENT / DECLARED_ONLY | 0 | 0 |

Field units: cashDividend percent 43 / unverified 256;
bonusShare percent 35 / unverified 214; rightShare all unverified.

**VERIFIED_DISTRIBUTION_EVENT** = every declared nonzero
entitlement field unit-verified against OCR'd percentages of a
sha256-verified notice. This clears the *event facts* only — the
record restriction still requires Agent 1/owner adjudication.
Verified records concentrate in GBBL, KBL, BARUN, FMDBL and peers
(see CSV `record_decision` column).

**PARTIALLY_CORROBORATED** = notice payload + OCR done, but ≥1
entitlement field could not be unit-verified (amount absent from
OCR text or ambiguous unit). These are the successor set of last
round's 70 uncorroborated records — flagged for image-level review
where OCR text is garbled (e.g. ICFC dividend letter has a broken
custom-font text layer). No clearance inferred.

**PENDING_OCR_EVENT** = payload verified, Agent 4's OCR batch not
yet complete — incremental processing continues as the index
grows.

**ZERO_DISTRIBUTION_EVENT** = declared amounts all zero —
information events only (e.g. AGM notices with no distribution).

## Merger items

- **NIMB `१:०.१०`**: remains **SINGLE_SOURCE_UNVERIFIED**. Agent 4
  case note confirms the NRB approval letter (doc 56523) states
  the ratio once; direction (NIBL:MEGA vs MEGA:NIBL) needs
  scheme-document/page-image review. No ratio admitted.
- **Doc 66007**: identified as the **KLBSL↔Jalpa Samudayik**
  merger announcement to NEPSE (final-agreement signing notice).
  OCR rendered all dates illegibly (`2050/93/92`, `2050/93/95`
  garble); pdftotext yields no text layer. Classified
  **NEEDS_IMAGE_REVIEW** — cannot be resolved from held OCR text;
  the KLBSL_JALPA_MERGER case note (MOU BS 2080/04/09, doc 64670)
  partially covers the chain. Restriction preserved.
- MATRI identity mismatch (KLBSL doc under MATRI symbol field)
  confirmed in Agent 4 case notes; carried through unchanged.

## Handoffs

- **Agent 1**: `agent10_ca_clearance_2026-12-03.csv` — per-record
  `record_decision` + embedded per-event JSON (amounts, units,
  dates, book-close/effective flags, approval-language samples,
  doc sha256s). 27 records carry VERIFIED event facts for
  certification review; 437 await OCR completion.
- **Agent 3**: same artifact — verified distribution chains for
  replay population; PENDING/partial tiers remain restricted.
- **Agent 8**: nothing is admissible — `admitted_records=0`
  throughout; unit-verified events are evidence inputs, not
  release candidates.
- **Agent 4**: OCR queue status embedded; image-review list =
  partially-corroborated events with garbled text layers + doc
  66007 + NIMB scheme document.
- **Agent 11**: this document + JSON/CSV + manifest
  (`agent10_ca_clearance_manifest_2026-12-03.json`, 21 sha256
  entries) = factual clearance evidence package.

`admitted_records=0` · no inferred clearance · no merges · no
production activation · PR #77/L5 frozen.
