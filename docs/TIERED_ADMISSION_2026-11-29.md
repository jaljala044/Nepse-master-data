# Tiered data admission — 2026-11-29

Implements the record-level tiered admission classification recommended in the
master-data assessment, replacing the implicit blanket HOLD with explicit
evidence tiers. Production admission is unchanged: `admitted` remains 0 and
every record keeps `status: HOLD` until the independent release gate is
implemented and signed off.

## Tiers

| Tier | Label | Evidence state | Permitted use |
|---|---|---|---|
| A | `A_VERIFIED_PENDING_RELEASE` | All per-record checks pass; only inventory-scope acceptance and independent release remain | Production-eligible once release gate is satisfied |
| B | `B_CROSS_SOURCE_VALIDATED_RESEARCH` | Geometry, identity and point-in-time valid; OHLC reproduced exactly by an independent secondary archive | Controlled research and backtesting |
| C | `C_PARTIALLY_VERIFIED_DEVELOPMENT` | No quarantine findings but lifecycle/session/scope evidence incomplete | Charts, exploratory analysis, development testing with warnings |
| D | `D_QUARANTINED` | Invalid geometry, conflicting business key, source mismatch, point-in-time violation, quarantine-inventory match, or unverifiable identity | Quarantined until resolved |

Tier assignment lives in `master_admission.assign_tier`; quarantine reasons are
fail-closed (any one forces Tier D). Tier A requires the reason set to be a
subset of the two process gates, so it is unreachable until lifecycle, session
and quarantine-scope evidence is actually supplied via `--evidence-manifest`.

## Cross-source (Tier B) input

`master_admission --cross-source <csv>` accepts the exception evidence
consensus matrix produced by `tools/exception_evidence_consensus.py`.
`cross_source_keys` qualifies a symbol/date key only when Chukul or ShareSansar
reports `all_ohlc_match == true` against the ledger values; LTP-only
corroboration does not qualify, and the candidate row's OHLC must equal the
ledger OHLC exactly or the key is ignored.

Current matrix coverage: **539 of 1,329 exception keys** qualify — 528 with
Chukul full-OHLC agreement plus the 11 keys (API, BGWT, HRL, MERO, RADHI,
RAWA, SPDL, UAIL and three others) that are triple-corroborated by Chukul,
ShareSansar and the SamirWagle floorsheet. The remaining 790 keys stay Tier C
(HLC-only or partial agreement) or Tier D where geometry/source checks fail.

## HRL conflict isolation

- The only HRL key in this repository's exception ledger is **HRL
  2026-04-29** (open 685.5 / high 685.0 / low 676.1 / close 679.2, volume
  74,867). It is triple-corroborated and is Tier B eligible.
- The assessment's "HRL 19 November 2026, low 480.00 vs 483.90" conflict is
  **not present in this repository's evidence inventories**. It must be
  quarantined at field level in whichever upstream repo holds that record;
  this repository has no HRL 2026-11-19 row to isolate.

## What this does not change

- No raw source mutation, no correction promotion, no interpolation.
- `admitted` stays 0; `status` stays `HOLD` for every record.
- Lifecycle verification for the 281 equities, session certification, and
  independent production acceptance remain open (P2, P5, P10).
