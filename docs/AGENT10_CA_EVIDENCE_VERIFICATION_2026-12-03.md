# Agent 10 — corporate-action evidence verification (P0)

Date: 2026-12-03 · Branch `agent10/ca-evidence-verification` ·
Producer inputs: Agent 4 PR #69 @`e1c55a9a0a0fd5839e7688125db4ffb8ad79cb8c`,
Agent 1 PR #78 @`f03b49e05621599409e4c57d59b562746c2cc7f8`.
Budget $0 · admitted_records=0 · no inferred clearance · Agent 4's
OCR was consumed, not duplicated.

## Method

`tools/agent10_ca_evidence_verification.py` independently re-verified
the 11 `CORROBORATED_CANDIDATE` entries in
`p_agent4_ca_verification_pass_2026-12-03.json` (of 983 ledger
entries): payload SHA-256 against the local captures payload store,
security identity, OCR page/line/keyword re-check, document-class
assessment, BS/AD + Devanagari ratio extraction, and corroboration
independence (numeric-Jaccard + shared BS dates + claimed-text
similarity).

## Results — all 11 payloads SHA256_MATCH, all claimed texts verified

| Group | Docs | Payload | Verdict |
|---|---|---|---|
| HDL `bonus_issue` ×2 | p158-13d9…, p158-89c0… | both match | **FALSE POSITIVE** — identical labor-court boilerplate inside two different quarterly reports (template text, not a share bonus). `SAME_CLAIMED_TEXT_TEMPLATE_OR_DUPLICATE` (num-jaccard 0.984) |
| CHCL `dividend` ×2 | p158-9023…, p158-9e6f… | both match | **RETROSPECTIVE** — two quarterly reports mention the SAME already-approved event: 26th AGM BS 2079/09/22 (AD 2023-01-06) approved 75% cash dividend + bonus shares, distribution ongoing. No new declaration, no ex/record date in evidence |
| EBL `bonus+dividend` ×4 | ca-1d9b…, ca-cb49… | both match | **DUPLICATE_NOTICE_CORROBORATION** — two payload scans of the SAME notice dated BS 2081/05/21 (AD 2024-09-06): proposed cash dividend ५.५३४% and bonus १०% on paid-up रु.11,76,79,03,880. **Proposal only** — pending NRB approval + AGM ratification |
| GMFIL `bonus+dividend` ×3 | ca-369b…, ca-87e1… | both match | **INDEPENDENT / COMPLEMENTARY** — original proposal (letter १०७८) and REVISED proposal (letter ११२०): 700% bonus + 0.37% dividend on रु.945,04,00,000 revised to **6.5% bonus (रु.6,17,76,000) + 0.3% dividend (रु.32,51,368.42)** after NRB regulatory-capital direction; board dates BS 2079/09/05 and 2079/09/11. **Proposal only** — pending 21st AGM |

Key finding for Agent 4/11: "corroborated" ≠ independent — HDL is
template text, EBL is a re-scan of one notice. Only CHCL and GMFIL
pairs carry genuinely distinct documents; and of those, CHCL is a
retrospective mention while GMFIL/EBL are **unapproved proposals** —
none establish an effective CA with BS/ex-date.

## Agent 1's 667 CA-restricted records

`agent10_ca667_relevance_map_2026-12-03.{json,csv}`: all 70 restricted
symbols have Agent 4 NEPSE-app CA events (`DECLARED_UNATTESTED`) —
the map identifies exactly which CA windows (added/expiry/AGM/book-
close dates + proposed cashDividend/bonusShare/rightShare) overlap the
restricted record dates. Only **EBL** intersects the 11 verified
candidates (2 restricted records: 2026-08-27, 2026-09-09, both
NONZERO_DISTRIBUTION_EVENT_IN_WINDOW). The verified notices do not
clear any restriction — they supply primary-document terms for human
review only.

## Missing notices / unresolved merger ratios

`agent10_ca_merger_ratio_investigation_2026-12-03.json`: 38 merger
documents; **30 lack ratio_candidates, 28 lack date_candidates** in
Agent 4's structured extraction. Ratios remain unresolved pending
human verification of original notice images (Agent 4 coordination
note). Predecessor dispositions (21 symbols HOLD_NO_CA_EVIDENCE) are
unchanged — no new primary notices acquired this round.

## Artifacts

- `evidence/agent10_ca11_verification_2026-12-03.{json,csv}`
- `evidence/agent10_ca667_relevance_map_2026-12-03.{json,csv}`
- `evidence/agent10_ca_merger_ratio_investigation_2026-12-03.json`
- `evidence/agent10_ca_verification_manifest_2026-12-03.json`
  (SHA-256 of every workspace input + output)
- `evidence/agent10_ca_workspace/` — vendored Agent 4/Agent 1 inputs
  + committed OCR text/fetch metadata (payloads stay local,
  hash-bound)
- `test_agent10_ca_verification.py` — 14 tests

## Handoffs

- **Agent 1**: 667 relevance map (which CA windows bind each
  restricted record).
- **Agent 3**: verified CA terms for chronology/lifecycle replay —
  proposals only, no effective dates.
- **Agent 4**: corroboration-independence findings (HDL template,
  EBL duplicate scan) + ratio-extraction gaps.
- **Agent 8**: no CA evidence qualifies for canonical admission;
  all DECLARED_UNATTESTED/proposal-stage.
- **Agent 11**: full verification matrix + manifest for independent
  acceptance.
