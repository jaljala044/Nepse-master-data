# P169 — Historical Lifecycle Recovery & Admission Integration

Date: 2026-12-02 · Branch: `agent3/p169-lifecycle-recovery`
(stacked on `agent3/p168-identity-classification` @ `6ea551a2`)
`admitted_records=0` throughout.

## T01 — Missing-identity register (recomputed, pinned)

`p169_missing_identity_register_2026-12-02.json` recomputes Agent-1's
unresolved set from the six P315 shard artifacts pinned by **git blob
SHA** on `agent1/historical-ohlcv-acquisition-2017-onward` (PR #46) —
reproducible references, no local paths:

- 486 unresolved symbols / 11,911 pairs (matches Agent-1's report).
- **24 symbols lack any identity record** (195 pairs).
- Reconciliation correction: the P168 narrative said "18 symbols";
  the committed artifact actually held **24** (including malformed
  `NIFRAUR85/`). P169's recomputation is authoritative.
- 258 additional symbols are covered by symbol only — Agent-1's
  candidates mostly lack `security_id`, so symbol-level coverage is
  weaker than ID-level; recorded as `covered_without_security_id`.

## T02 — Predecessor identity investigation

All 24 missing symbols verified **absent from every acquired
authoritative source** (NEPSE security list/details/classification,
CDSC ISIN registry, company list). Floorsheet-reconstructed OHLCV
(p213 verified corpus) shows trading evidence:

- **21 symbols** = `floorsheet_traded_predecessor_candidate`
  (NIB, NIBPO, NLBBL, NSEWA, PIC, SLICL, UIC, UMB, WOMI, CLBSL,
  PLIC, RHPC, SIC, NNLB, KLBSL, PLI, SDLBSL, SGI, SNLB, KLBSLP,
  +1) — predecessor/delisted entities requiring Agent-4
  corporate-action evidence for identity intervals.
- **2** = `no_evidence_anywhere`; **1** = malformed symbol
  (`NIFRAUR85/` — flagged as Agent-1 artifact data-quality issue).
- Upstream lifecycle events cross-referenced (e.g., NLBBL→NMLBBL
  merger chain in pr469 baseline events).
- **0 identities fabricated; 0 resolved** — routed to Agent-4.

## T03 — Notice PDF extraction

All 30 lifecycle-notice PDFs + 4 image attachments processed
per-page:

| Quality | Count |
|---|---:|
| clean text | 2 |
| font_garbled (custom encoding) | 10 |
| sparse_or_scanned | 12 |
| unparseable | 2 |
| image_only | 4 |

Only 2 keyword-level events extracted (both `confirmed=false` —
keyword matches are not lifecycle events). Same font-encoding
limitation class as P164/P165. **0 confirmed lifecycle events.**

## T04 — Remaining instrument classification

New permitted evidence: NEPSE `/api/nots/security/{id}` detail for
all 171 previously-unclassified symbols — the exchange's official
`securityName` carries explicit instrument terms ("Promoter Share",
"9% Perpetual Non Cumulative Preference Share").

- **146 newly classified** via `nepse_security_name` vote.
- Final counts: ordinary_equity 490, **promoter_share 265**,
  preference_share 8, debenture 90, mutual_fund 74,
  **unclassified 25** (down from 171).
- 25 still unclassified — kept unavailable, no guessing.

## T05 — Lifecycle dates

365 delisted + 27 suspended candidates evaluated against notice
PDFs, upstream lifecycle events and acquired sources: **0 verified
effective dates recovered** — no dated exchange notice, issuer
disclosure or Agent-4 record exists in acquired evidence. Current
status never implies a date; all remain `dates_unknown`.

## T06 — Date-specific identity resolver

`tools/p169_lifecycle_recovery.py resolver` — executable, fail-closed:

- `NIMB` + `2020-01-01` → `PREDECESSOR_UNRESOLVED` (P137 boundary);
  `NIMB` + `2024-01-01` → `RESOLVED` security_id 132.
- `NABIL` → `RESOLVED` id 1; pre-2007 dates → `PRE_LISTING_OBSERVATION`.
- Unknown symbol → `UNKNOWN_SYMBOL`; unknown sid → `UNRESOLVED`;
  symbol↔sid mismatch → `UNRESOLVED` (never silently anchored).
- 10 tests cover reuse, ambiguity, pre-listing, mismatch, forged
  paths.

## T07 — Admission requests (P165-schema, P166-contract)

All 118 P168 candidates rebuilt in the exact P165 request schema
(`record_key`/`proposed_value`/`event_semantics`/`evidence`/
`evidence_sha256`): **118/118 pass `verify_request_integrity`**.
Evidence entries bind real manifest-capture SHA-256s. All
`PENDING_INDEPENDENT_REVIEW` — unsigned review packages only.

## T08 — Agent-8 producer interface

`p169_agent8_release_interface_2026-12-02.json`: per-request
`expected_approval` bindings (the exact fields the vendored P166
verifier recomputes) + **rejection proofs: 118/118 unsigned
approvals rejected** (`BLOCKED_APPROVAL` with empty keyring →
fail-closed). Contract `p166.identity_record_approval.v1`; keyring
absent → `KEY_UNAVAILABLE` downstream.

## T09 — Universe export

`p169_security_universe_export_2026-12-02.json` segments identities
per consumer (Agents 1/2/5/6/7/8), separating 281 date-anchored
(`historically_verified`) from snapshot-only records; unknown
effective dates never represented as verified history.

## T10 — Coverage

- Newly acquired bytes: 171 security-detail JSONs (~0.5 MB) +
  manifests; notice PDFs were P168 acquisitions (reused, not
  re-downloaded).
- Documents processed: 30 PDFs + 4 images.
- Lifecycle events recovered: **0 confirmed** (2 keyword-level).
- Predecessor identities resolved: **0** (21 candidates routed to
  Agent-4); classifications resolved: **146**.
- Effective dates verified: **0 new**.
- Review-ready requests: 118 (all integrity-valid).

## Files

- `tools/p169_lifecycle_recovery.py`, `tests/test_p169_lifecycle_recovery.py` (10 tests)
- `evidence/p169_{missing_identity_register,predecessor_investigation,
  notice_pdf_extraction,instrument_classification,lifecycle_dates,
  admission_requests_v2,agent8_release_interface,
  security_universe_export}_2026-12-02.json` (+ unprefixed)
- `evidence/p169_incremental/raw/nepse_details/` (171 captures + manifest)

## Boundaries

`admitted_records=0`; no fabricated identities/dates, no repeated
acquisition, no self-approval, no merges, no canonical activation.
