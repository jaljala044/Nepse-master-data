# P164 — Primary-Source Listing & ISIN Evidence Review

Date: 2026-12-01 · Branch: `p164/listing-isin-document-review` (stacked
on `agent3/p162-intake-readiness` @ `dd453164`, draft PR, unmerged) ·
Agent 3 · `admitted_records=0`

## Scope

Document-level review of the two P162 queue categories —
`listing_commencement` (25 refs) and `isin_identity` (103 refs) —
against the hash-verified P158 payloads. This is **document review,
not admission or lifecycle adjudication**: no listing dates, ISINs,
first-trading dates, symbol continuity or merger continuity are
inferred or assigned.

## Method

`tools/p164_listing_isin_review.py review` (deterministic, read-only):

1. Selects the 128 queue entries whose primary `classification` is a
   target category; every entry gets an explicit disposition — nothing
   is silently dropped.
2. **Integrity gate:** payload must exist, reproduce the queue
   `sha256`, and match the recorded `byte_size` (when present). Any
   failure → `UNREADABLE_OR_INCOMPLETE` before any text is trusted.
3. **Text-quality gate:** pypdf full-text extraction (≤250 pages).
   Encoding-garbled output (printable but no dictionary structure —
   custom font encodings without ToUnicode) →
   `UNREADABLE_OR_INCOMPLETE` (`garbled_text_encoding`), never
   `NO_RELEVANT_EVIDENCE`.
4. Evidence scan: page-level regex patterns for listing /
   commencement-of-trading / floor-sheet / listing-approval and for
   ISIN labels, ISIN-formatted values (`[A-Z]{2}[A-Z0-9]{9}[0-9]`) and
   ISIN change/allotment phrasing. Up to 8 verbatim ≤200-char excerpts
   with page numbers.
5. Verbatim event-date candidates are captured near evidence hits
   (Bikram Sambat and AD formats recorded **unconverted**); document
   publication date (`submitted_date`) is kept strictly separate from
   event effective dates.
6. Deterministic classification:

   | Class | Rule |
   |---|---|
   | `DIRECT_PRIMARY_EVIDENCE` | excerpt explicitly asserts the fact — dated listing/commencement statement, or ISIN value/label bound in text |
   | `PARTIAL_PRIMARY_EVIDENCE` | relevant statement that does not establish the event (e.g. "shares are listed on NEPSE" boilerplate) |
   | `NO_RELEVANT_EVIDENCE` | document parsed cleanly, nothing relevant found |
   | `AMBIGUOUS` | evidence present but conflicting or unbindable to the security |
   | `UNREADABLE_OR_INCOMPLETE` | payload/hash/size/text-extraction failure |
   | `NOT_REVIEWED` | reserved; unused |

## Results — 128/128 references dispositioned

All 128 payloads present and **SHA-256 + byte-size verified** before
review; 125 documents text-extracted cleanly, 3 garbled.

| Classification | Count |
|---|---:|
| `DIRECT_PRIMARY_EVIDENCE` | 7 |
| `PARTIAL_PRIMARY_EVIDENCE` | 16 |
| `NO_RELEVANT_EVIDENCE` | 101 |
| `AMBIGUOUS` | 1 |
| `UNREADABLE_OR_INCOMPLETE` | 3 |
| `NOT_REVIEWED` | 0 |

### Direct evidence found (all `listing_commencement`; **zero ISIN direct evidence**)

- **ALICL — 6 documents** (quarterly reports, 2023-11→2026-08): each
  states verbatim *"The company was listed on Nepal Stock Exchange on
  date 2067/01/03 and started the share trading on date 2067/01/29."*
  → listing date candidate `2067/01/03` BS and trading-start candidate
  `2067/01/29` BS, both preserved in `event_date_candidates`
  (publication dates 2023-11-17…2026-08-17 are separate). Consistent
  across all six filings — **no conflict**.
- **HBL — 1 document** (2023-06-02): *"…number of shares allotted to
  shareholders of erstwhile Civil Bank Limited were listed on
  2079/11/25."* → listing-date candidate `2079/11/25` BS for the
  Civil-Bank successor shares.

### Partial evidence (16)

All `listing_commencement`: MNBBL (9) and CBBL (7) quarterly reports
containing boilerplate *"The shares … are listed on Nepal Stock
Exchange."* — supports **listed status only**; establishes no
commencement or first-trading date.

### Ambiguous (1)

SADBL (2026-01-26): *"…approved bonus share from 21st AGM and listing
of these bonus shares is under process."* — a pending listing
process, not an established fact; unbindable to a completed event.

### Unreadable/incomplete (3)

OHL ×2 and EDBL ×1 `isin_identity` documents extract as encoding-
garbled text (broken font encodings) — flagged for OCR or
re-acquisition; **not** counted as evidence of absence.

### ISIN finding

Across all 103 `isin_identity` targets: **no ISIN-formatted value and
no ISIN assignment/change statement exists in any cleanly extracted
document.** The P162 `isin_identity` queue labels were keyword-level
triage (substring noise); this review supersedes them with
content-level dispositions. ISIN identity remains **unresolved for
every symbol** in this corpus.

## Conflicts

`cross_document_conflicts: []` — after capturing *all* verbatim date
candidates per document, the six ALICL filings agree on both dates
(`2067/01/03` listing, `2067/01/29` trading start). An earlier
single-date extraction appeared to conflict; the two dates are
distinct facts (listing vs trading commencement), now both recorded.

## Unresolved facts (31 across 29 symbols)

- `listing_commencement_date` unresolved: **BPCL, CBBL, MNBBL, SADBL**
  — captured docs assert listed status or pending process only.
  Needed: NEPSE listing-approval / commencement circular or official
  listing record stating the effective date.
- `isin_assignment_or_value` unresolved: **27 symbols** — needed:
  official ISIN allocation record or NEPSE security-master entry.

Absence in these documents is **not** proof the events never occurred
— the corpus is quarterly/AGM filings, not listing circulars.

## Artifacts

- `evidence/p164_listing_isin_review.json` (+ `…_2026-12-01.json`
  stamped copy) — per-document dispositions, page-level evidence,
  conflicts, unresolved facts.
- `evidence/p164_listing_isin_evidence_index.csv`
  (+ stamped copy) — one row per reference.
- `tools/p164_listing_isin_review.py`,
  `tests/test_p164_listing_isin_review.py` (12 tests).

## Reproduce

```bash
python3 tools/p164_listing_isin_review.py review \
  --queue evidence/p162_document_review_queue.json \
  --acquisition-dir <p158 acquisition dir> \
  --out-dir evidence --stamp 2026-12-01
```

(Payloads are gitignored; run on the acquisition host or after
re-running the P158 `download` pass.)

## Boundaries

No admissions, approvals or signatures; `admitted_records=0`; no
lifecycle/identity/corporate-action records changed; P154–P161 and
P162 outputs untouched; P158 payloads unmodified (read + re-hash
only); P163 quarantine work untouched. Dates are verbatim BS/AD
strings — calendar conversion is deliberately left to downstream
verified tooling.
