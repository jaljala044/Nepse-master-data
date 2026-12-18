# P168 — Historical Security Identity & Instrument Classification

Date: 2026-12-02 · Branch: `agent3/p168-identity-classification`
(stacked on `agent3/p167-security-master-acquisition` @ `89b22557`)
`admitted_records=0` throughout. Review-only; nothing admitted,
promoted or merged.

## T08 — Source integrity (gate before extraction)

All **66 captures** re-verified against manifests before any
extraction: 63 P167 captures + 3 secondary-probe captures (now
declared in `fetch_manifest_secondary.json`) — **0 missing, 0
hash/size mismatches, 0 unmanifested files**. P168 incremental
captures (11 notice-index pages + 30 lifecycle-notice PDFs) verified
against their own manifests — all OK. Artifact:
`evidence/p168_source_integrity_2026-12-02.json`.

## T01 — Instrument classification (952 symbols)

Authoritative metadata only — NEPSE classification
`instrumentType.code`, company-list `instrumentType`, CDSC
`isinscrip` ISIN-type. Name text recorded as a weak hint, never a
sole basis; ticker suffixes never used.

| Class | Count |
|---|---:|
| ordinary_equity | 490 |
| promoter_share | 124 |
| preference_share | 3 |
| debenture | 90 |
| mutual_fund | 74 |
| other | 0 |
| unclassified (no authoritative metadata or conflicting votes) | 171 |

Conflicting-source records are kept `unclassified`, never
majority-voted. Sanity check: ordinary_equity=490 equals the
company-list `Equity` count exactly.

## T02 — Immutable identity

941 of 952 symbols carry a stable NEPSE `security_id`; 11 have none
(recorded, not fabricated). Identities are keyed by `security_id`;
symbols are effective-dated labels. **0 competing symbol→id
collisions, 0 same-name multi-id merges performed** — competing
company-name groups are preserved as candidates for adjudication.

Resolved ticker-reuse cases:
- **NIMB (security_id 132)** — P137 boundary stands: predecessor
  bars end 2023-01-10, successor valid_from 2023-02-23.
- **HBL successor shares** — remains with Agent-4 (corporate-action
  domain), referenced not duplicated.

Note: the assignment's "S01/S02" had no literal referent in the
repo, registers or PRs; interpreted as the competing-identity cases
above and handled generically (any symbol→multi-id or name→multi-id
collision is preserved, never merged).

## T03 — Missing ISINs (420 records)

Investigated genuinely new permitted evidence: CDSC
`/Home.Investor.isinscrip/export` → 404; CDSC `/api`, `/company`,
`/scrip`, `/isin`, `/isindetail` → 500 (nonexistent); CDSC
`registeredcompany` table carries no ISIN/symbol columns (names +
addresses only). NEPSE endpoint inventory is exhausted — every
identity endpoint already captured in P167. **0 new ISINs
recoverable** from permitted public sources; the 420 stay
`isin_unknown` — not fabricated, no successor-ISIN assignment.

## T04/T05 — Lifecycle & 2015+ universe candidates

New evidence acquired: NEPSE notice index (219 notices, 11 pages)
+ 30 lifecycle-keyword notice PDFs, all hash-preserved. Per-symbol
lifecycle state candidates (evidence-bound, never inferred from
current status alone):

| State candidate | Count |
|---|---:|
| eligible_trading_candidate (A + permitted + dates) | 281 |
| active_unconfirmed_eligibility | 265 |
| suspended_candidate | 27 |
| delisted_candidate | 365 |
| inactive_candidate | 3 |
| unknown_lifecycle | 11 |

Delisted/suspended securities carry **no effective dates** in any
acquired source — delisting dates remain unknown pending regulatory
notices or issuer disclosures. Notice-derived events are attached
per-symbol with verbatim AD/BS dates where present.

## T06 — Agent-1 unresolved-pair identity coverage

Agent-1 P315 unresolved pairs (11,911 pairs / 486 symbols,
extracted read-only from his branch shards — his values untouched):

- **11,716 pairs** covered by symbol identity; **787 pairs** carry
  `security_id`, **all 787** match our identity universe.
- **195 pairs across 18 symbols have NO identity record**:
  HGI, KMFL, LBL, **NIB**, NIBPO, NLBBL, NSEWA, PIC, SLICL, UIC,
  UMB, WOMI, CLBSL, PLIC, RHPC + 3 more — predominantly
  predecessor/renamed securities absent from the current NEPSE
  universe (e.g., NIB = Nepal Investment Bank, NIMB merger
  predecessor). These are genuine identity-coverage gaps requiring
  Agent-4 corporate-action evidence — **not** resolvable from
  current-source acquisition.
- 0 ambiguous symbol→multi-id mappings among his symbols.

## T07 — Agent-6 handoff

`p168_agent_handoffs_2026-12-02.json` → 941 effective-dated identity
references (security_id, symbol, ISIN, instrument class, company,
sector where source-provided, listing/trading dates where known,
lifecycle state candidate, restrictions). Sector *membership*
collection remains Agent-6's domain.

## T09 — Admission requests

`p168_admission_requests_2026-12-02.json`: **118 requests** for new
identity candidates meeting the support bar (≥2 agreeing
authoritative instrument votes + ISIN + not in canonical master).
All `PENDING_INDEPENDENT_REVIEW`, `admitted_records=0`, restrictions
bound (candidate-only, no continuity claims, unknown effective
dates). No signatures generated.

## T10 — Coverage

- Instruments: 952 classified (table above).
- Historical ordinary-equity universe: 490 ordinary_equity +
  124 promoter_share records identified; 281 with verified
  listing/trading dates.
- Newly recovered ISINs: **0** (exhausted permitted sources).
- Verified effective dates: unchanged from P167 (281 actives).
- Resolved ticker-reuse: NIMB (P137), HBL successor (Agent-4).
- Ambiguous identities: 0 symbol collisions; N competing-name
  groups preserved for adjudication.
- Review-ready requests: 118.
- Bytes downloaded (P168 incremental): ~4.2 MB (11 notice pages +
  30 PDFs); P167 captures unchanged (63 + 3 declared secondary).

## Files

- `tools/p168_identity_classification.py` — integrity gate,
  classifier, identity builder, lifecycle/universe, handoffs,
  request builder (deterministic; `--no-fetch` n/a, reads preserved
  raw).
- `tests/test_p168_identity_classification.py` — 9 tests.
- `evidence/p168_{source_integrity,instrument_classification,
  security_identities,lifecycle_universe,agent_handoffs,
  admission_requests}_2026-12-02.json` (+ unprefixed copies).
- `evidence/p168_incremental/raw/` — 11 notice pages + 30 PDFs +
  manifests; `fetch_manifest_secondary.json` (P167).

## Boundaries

`admitted_records=0`; no canonical admission, no lifecycle
promotion, no ISIN inference, no signatures, no self-approval,
no merges, Agent-1's OHLCV values untouched.
