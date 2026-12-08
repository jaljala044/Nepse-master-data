# ShareHub LTP archives — candidate-derivation rule decision

Date: 2026-11-29
Backlog item: candidates expansion remainder (P1–P10 next-phase #4).

## Question

Can ShareHub monthly LTP cache rows (`data/staging/sharehub_ltp_cache/`,
P113 sweep) be converted into `admission_candidates` rows?

## Decision: NO — keep LTP as corroborating evidence only

Admission candidates require full OHLCV geometry
(`open/high/low/close/volume`) per `docs/V301_MASTER_ADMISSION.md`
required fields and `master_admission.evaluate` (`invalid_ohlcv` on
missing/non-finite fields). A monthly last-traded-price print provides:

- one price per month (not per session) — cannot supply open/high/low;
- no volume, no trade-date granularity within the month;
- no session binding — LTP date ≠ verified session necessarily.

Any synthetic derivation (e.g., setting OHLC = LTP, volume = 0 or
forward-filled) would fabricate fields the contract explicitly forbids
("no interpolation, forward-fill"). `release_allowed` stays False for
all such rows by construction in `nepse_ato_semantics`-class tools.

## Permitted uses (already in place)

- Lifecycle first-trade corroboration: ShareHub monthly LTP is one of
  the archives in `evidence/pr469_external_lifecycle_sweep_2026-11-29.json`
  and the P113 sweep — reference-only, never a candidate.
- Cross-check evidence for Tier B corroboration where an independent
  archive reproduces ledger OHLC (`master_admission.cross_source_keys`
  requires full OHLC match — LTP-only cannot qualify).

## If LTP-derived candidates are ever wanted

They would need a documented upstream derivation rule producing genuine
OHLCV (e.g., ShareHub floorsheet contract aggregation — now partially
covered by P119 `yonepse` floor_sheet/daily for 2024+), plus session
binding and field-level provenance. That is floorsheet backfill work,
not an LTP transform.
