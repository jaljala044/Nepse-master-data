# Agent 10 — final CA event adjudication (667 restricted records)

Date: 2026-12-03 · Branch `agent10/ca-final-adjudication` ·
Upstream: Agent 4 `ebe74cb6` (successor of `fed2ba11` — app-CA PDF
recovery 724/724 filePaths, OCR register, p355 triggering events,
ratio review notes). OCR consumed read-only; not duplicated.
`admitted_records=0`; all verdicts UNVERIFIED_OCR_REVIEW /
DECLARED_UNATTESTED.

## Adjudication tiers (667 records)

| Tier | Records | Meaning |
|---|---|---|
| PRIMARY_DOC_VERIFIED | **91** | notice PDF SHA-256-verified + OCR text present + declared cashDividend/bonusShare/rightShare corroborated by extracted percentages |
| PRIMARY_DOC_HELD_OCR_NO_CORROBORATION | **70** | PDF verified + OCR done, but declared amounts NOT found in OCR text — needs image-level review (OCR may have missed tabular amounts) |
| PRIMARY_DOC_HELD_PENDING_OCR | **506** | PDF payload verified byte-exact; Agent 4's app-CA OCR batch still in progress (213/724 docs done at consumption time) |
| DECLARED_ONLY | **0** | every referenced filePath now has a fetched, hash-verified payload (incl. 37 JPEG notices recovered as `.jpg`) |

Bug fixed during adjudication: docs-index contains duplicate fetch
attempts (JPEG bodies initially rejected, later saved as `.jpg`) —
resolver now prefers payload-bearing records and uses the actual
stored filename, not a hardcoded `.pdf`.

## 2026 events priority

The 91 PRIMARY_DOC_VERIFIED records are the strongest candidates —
each has a hash-bound notice image whose OCR text corroborates the
declared distribution amounts. Example: EBL 2026-08-27
(cashDividend 10%, bonusShare 5%, FY2082-83 declaration notice
`Nepse upload_1787824331938.pdf`). Full per-record document
bindings are in `agent10_ca_adjudication_2026-12-03.{json,csv}`.

## Merger adjudication

- **Missing-OCR vs absent-info reconciled**: 37/38 merger docs now
  yield dates (fused-digit pattern `mtree२०८०१२।२०` added; word-
  month BS dates already added last round). Sole remaining gap:
  **66007 (MATRI←KLBSL final MOU)** — dates exist in the document
  but OCR rendered them as Latin-digit garble (`0850/93/92`,
  `2050/93/95`) — illegible OCR, NOT absent information; requires
  image-level re-OCR or human check.
- **Ratio reconciliation**: 5 docs carry ratio candidates
  (NIMB १:०.१०, SALICO १००:८०, LSL/SRBL १:१, SPIL bonus 14.25%);
  the other 30 genuinely lack ratio text — confirmed by full-corpus
  keyword scan, not extraction failure.
- **NIMB swap-ratio ambiguity**: `१:०.१०` appears twice inside the
  NRB final-approval letter (doc 56523) — internally consistent but
  **single-source**; direction (which legacy share maps to how many
  NIMB shares) and OCR fidelity (`.१०` vs possible `.९०`) require
  image verification. No independent corroboration found in the
  held corpus (annual reports, app notices, press releases).
  Verdict: SINGLE_SOURCE_UNVERIFIED — flagged for Agent 4/human
  image check; no ratio admitted.
- Additional swap ratios recovered from financial-statement OCR
  (context, not merger-doc evidence): Global IME Bank+BOK 1:1
  (joint op 25 Poush 2079), Nabil+NBB ~1:0.43 per 100, GIBL Capital
  0.6115:1 — recorded for Agent 4's ratio ledger.

## Suspension/resumption

Status unchanged: trading-halt mentions inside merger notices
(64628, 64398, 64670, 61048); no standalone suspension/resumption
series recovered. NLO scan empty. Coordinated with Agent 4 —
remains BLOCKED_EXTERNAL on NEPSE/NLO primary notices.

## Artifacts

- `evidence/agent10_ca_adjudication_2026-12-03.{json,csv}` —
  per-record tiers + per-document bindings
- `evidence/agent10_ca_merger_reconciliation_2026-12-03.csv`
- regenerated `agent10_ca_primary_recovery_2026-12-03.json` (37/38
  dated) + `agent10_ca667_relevance_map_v2` (unchanged counts)
- `test_agent10_ca_adjudication.py` + updated recovery tests (20)
- manifest regenerated covering all inputs/outputs

## Handoffs

- **Agent 1**: 91 verified-tier records for factual certification;
  506 pending Agent-4 OCR completion.
- **Agent 3**: effective-dated chains + adjudication tiers for
  lifecycle replay.
- **Agent 4**: OCR-pending queue (506 records' docs), NIMB ratio
  image check, 66007 re-OCR request, JPEG fetch fix confirmation.
- **Agent 8**: nothing admissible; tiers are research-only.
- **Agent 11**: adjudication matrix + manifest for acceptance.
