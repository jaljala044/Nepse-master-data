# Agent 10 — primary corporate-action evidence recovery

Date: 2026-12-03 · Branch `agent10/ca-primary-evidence-recovery` ·
Upstream consumed: Agent 4 `agent4/local-ocr-evidence-recovery`
@`1099dab0` (newer than PR #69 head `e1c55a9a` — includes merger
doc re-acquisition, 252-doc CA-notice OCR, app-CA timeline, p355
resolution, BS/AD audit). Agent 1 p355 input vendored.
OCR was NOT redone — only Agent 4's OCR text was re-extracted.
`admitted_records=0`; nothing below is an effective CA unless a
human verifies the notice images.

## 1. Merger documents (38) — deep re-extraction

`tools/agent10_ca_primary_recovery.py` re-extracts from Agent 4's
committed OCR page text: every BS date (numeric AND Devanagari
word-month form, e.g. "२०८० असार २९ गते"), role-classified
(suspension/book-close/AGM/regulatory/MOU/joint-operation/listing),
plus swap-ratio candidates.

Results vs Agent 4's structured pass:

| Metric | Agent 4 | Agent 10 recovery |
|---|---|---|
| docs missing dates | 28 | **2** (27 newly filled; 36/38 have dates) |
| docs missing ratios | 30 | 30 — **confirmed absent from notice text**, not an extraction failure (MOU/approval notices genuinely do not state swap ratios) |
| docs with effective markers | n/a | 14 (joint-operation/unified-transaction roles) |
| suspension mentions | n/a | 2 docs (64628 PLI suspension notice, 64398 UAIL) |

Stage classification: 18 FINAL_MERGER_AGREEMENT, 10
REGULATORY_APPROVAL, 6 MOU, 1 GM_APPROVAL, 2 JOINT_OPERATION,
1 UNCLASSIFIED (55682 CEO appointment — administrative, correct).

### Effective-dated chains established (UNVERIFIED_OCR_REVIEW)

- **NIMB←NIB**: swap **१:०.१०** (doc 56523); NRB approval
  2079/09/17, SEBON approval 2079/09/19, **joint operation from
  2079/09/27** (doc 58574, AD 2023-01-11).
- **SALICO←SIC**: swap **१००:८०** (doc 59822); 15-day trading
  suspension from 2079/11/29; joint operation 2079/11/29.
- **SRBL/LSL←LBL**: swap **१:१** (docs 64392/64393); joint
  operation 2080/03/26–29 (AD 2023-07-11/14).
- **UAIL←UIC**: joint operation 2080/02/14 (AD 2023-05-28) with
  trading suspension.
- **SMPDA←SDLBSL**: NRB final approval 2081/02/02; joint
  operation/transaction close 2081/03/24–30 (AD ~2024-07).
- **MATRI←KLBSL / PMLI←PLI / SPIL←PIC / SWMF←WOMI / NMLBBL←NLBBL /
  LGIL←SIC / AIL←UIC / HLI←PLI+PLIC**: chains reach MOU/final-
  agreement/regulatory stages; no effective marker in held docs.

Only **LSL** and **SMPDA** among the 70 restricted symbols are
merger successors; **zero** restricted records fall inside the two
AD windows (2023-05-23→07-14, 2023-09-01→2024-07-14) — the 667
restricted records are 2026-dated. Merger evidence therefore does
not bear on the current restricted cohort.

## 2. Integrity verification

- **38/38** recovered notice PDFs/JPGs SHA-256-match Agent 4's
  `doc_sha256` (incl. 65892 which is a JPG, not PDF).
- **252/252** CA-notice payloads SHA-256-match Agent 4's OCR
  register byte-exact.
- **0** upstream BS→AD mismatches across all claimed
  `date_candidates` (19 checked).

## 3. BS→AD deterministic fixtures

`bs_ad_fixtures` — 7/7 pass: anchors 2077/04/01→2020-07-16,
2078/12/01→2022-03-15, 2080/04/01→2023-07-17, 2081/05/21→2024-09-06;
boundary 2000/01/01→1943-04-14; out-of-range 2089/12/31→None;
**ambiguity probe**: bare `2024-09-06` converts as BS→1967-12-21 —
confirming Agent 4's `AMBIGUOUS_BS_VS_AD` hazard; bare dates must
never be treated as AD without explicit_bs_field/context.
112 merger dates recomputed, 0 conversion failures. OCR-suspect
BS `2081-02-30` retained with raw text (Jestha may have 32 days in
leap BS years — needs image check, not auto-rejected).

## 4. Suspension / resumption

Keyword scan over all available OCR corpora (merger 38 + CA notices
252 + p158 738-batch): genuine trading-suspension content found in
merger docs only (64628, 64398, 64670, 61048 context lines). NLO
suspension capture scan is empty (`pages: []`). No standalone
suspension/resumption notices recovered — remains
BLOCKED_EXTERNAL on NEPSE/NLO primary notices.

## 5. 667-record relevance map v2

`agent10_ca667_relevance_map_v2_2026-12-03.{json,csv}`:
- 667 records re-joined: **156** carry Agent-4 candidate OCR events
  (19 symbols), **611** have symbols with nonzero-ratio app events,
  **0** merger-window hits.
- All rows `REMAINS_RESTRICTED` / `DECLARED_UNATTESTED` /
  `admitted_records=0`.

## 6. App-CA timeline join

651 timeline events across the 70 restricted symbols; 252 events
carry nonzero structured ratios (cashDividend/bonusShare/
rightShare). These are NEPSE-app declarations — DECLARED_UNATTESTED,
not effective-dated evidence.

## Artifacts

- `evidence/agent10_ca_primary_recovery_2026-12-03.json` (+ 2 CSV)
- `evidence/agent10_ca667_relevance_map_v2_2026-12-03.{json,csv}`
- `evidence/agent10_ca_primary_recovery_manifest_2026-12-03.json`
  (SHA-256 of all 79 inputs + 5 outputs)
- `evidence/agent10_ca_workspace/merger_ocr/` — vendored OCR page
  text (38 docs)
- `test_agent10_ca_primary_recovery.py` — 14 tests

## Handoffs

- **Agent 1**: map v2 + merger windows (no overlap with 667).
- **Agent 3**: effective-dated merger chains for lifecycle replay.
- **Agent 4**: word-month BS dates + ratio-absence confirmation +
  stage taxonomy feedback.
- **Agent 8**: nothing qualifies for admission; all UNVERIFIED.
- **Agent 11**: full matrix + manifest.
