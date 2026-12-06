# Corporate-action cohort reconciliation — 2026-12-06

**Research-only; no admission or adjustment authorization.**

## Pinned GitHub evidence

- Earlier checkpoint: [PR #89](https://github.com/jaljala044/Nepse-master-data/pull/89), whose preserved PR description reports verified distribution `86`, partial `333`, zero-tier `48` after its earlier evidence refresh.
- Successor snapshot: [PR #89 commit `282051e9b80cbfd921d9811ed455e81edd3f95d2`](https://github.com/jaljala044/Nepse-master-data/commit/282051e9b80cbfd921d9811ed455e81edd3f95d2), `evidence/agent10_ca_clearance_2026-12-03.json`, content blob `4fd22a38ff65cc893e3a401a0ebbc7076b84139c`. The successor manifest `evidence/agent10_ca_clearance_manifest_v2_2026-12-05.json` declares source SHA-256 `83e7db07df8c6a03566e1fae6f4b6d5a93deae9f9e7afb2805cb656c5dc89250`; this report does **not** independently recompute that byte hash.
- Existing [reconciliation explanation](https://github.com/jaljala044/Nepse-master-data/blob/282051e9b80cbfd921d9811ed455e81edd3f95d2/docs/AGENT10_CA_CLEARANCE_MANIFEST_RECONCILIATION_2026-12-05.md) preserves v1 hashes and identifies an upstream evidence regeneration, not a silent rewrite.

## Independently counted successor-record population

Parsed the committed successor `records[]` and grouped by `record_decision`; the result matches the file's declared `record_tiers`.

| Record decision | Records | Event entries embedded in those records | Distinct symbols | `effective_mentioned: true` event entries |
|---|---:|---:|---:|---:|
| VERIFIED_DISTRIBUTION_EVENT | 155 | 221 | 24 | 1 |
| PARTIALLY_CORROBORATED_EVENT | 464 | 610 | 55 | 8 |
| ZERO_DISTRIBUTION_EVENT | 48 | 70 | 7 | 0 |
| **Total** | **667** | **901** | **Not additive across tiers** | **9** |

The file's separately reported `event_tiers` are **155 verified, 669 partial and 77 zero = 901 events**. These are event populations, **not** the 667 record populations; counts must not be compared or summed across units.

All 901 embedded event entries carry `approval_status: DECLARED_UNATTESTED`. The nine event-level mentions of effective dates are **not independently verified dates**; even the one mention within a verified-distribution record does **not** constitute acceptance. No effective-date or approval certification follows from these fields.

## Disposition

- Earlier `86/333/48` values are a historical checkpoint; do not combine with successor `155/464/48`.
- Use **155/464/48 record tiers** from the pinned successor when preparing review-only workloads, while preserving original versions and their manifests.
- No newly cleared corporate actions or 211,311-ledger rows; `admitted_records=0`.
- Independent acceptance stays at its separately controlled baseline of 14/40; production HOLD, AI and BUY disabled.
- The successor #100 mixed-event gate must pass exact-head CI **again** after this documentation commit; no earlier green run is transferable to a modified head.
