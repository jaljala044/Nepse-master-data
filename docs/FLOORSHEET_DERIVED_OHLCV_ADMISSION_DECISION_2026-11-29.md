# Decision package — floorsheet-derived OHLCV admission semantics (T10)

Date: 2026-11-29. Scope: the 655 `FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING`
gap keys now carrying derived OHLCV in
`evidence/gap_key_floorsheet_derived_ohlcv_2026-11-29.csv` (6 dates:
2026-03-01, 2026-04-24/27/28/29, 2026-07-24).

## What the derived rows are

Per-symbol-day aggregates of the HF `urekmazino69` floorsheet contract
tape (and the yonepse JSON for 2026-07-24): open/close = first/last trade
rate by timestamp, high/low = rate extremes, volume = Σ quantity, plus
`lot_*` columns excluding qty<10 odd-lot prints.

## Arguments for admission

- Floorsheet is exchange-published trade data (NEPSE floorsheet), the same
  class of evidence as broker summaries — arguably *primary*, not secondary.
- 2026-07-24 completeness check: floorsheet↔official today-price diff was
  347=347 symbols, zero real differences — the tape is complete and exact
  on quantity for a fully-covered session.
- All 655 keys sit on `verified_open` sessions; 473 are
  `within_verified_lifecycle`.

## Arguments against (current design: evidence-only)

- **Single-source**: derived OHLCV comes from one scrape (HF mirror of the
  NEPSE floorsheet). No independent archive carries these symbol-days —
  that is precisely why they are gap keys. Tier A requires the
  two-source/independent-evidence bar used elsewhere.
- **Odd-lot contamination**: raw aggregates include odd-lot prints; the
  lot-filtered columns mitigate but odd-lot trades are legitimate tape —
  excluding them changes the true high/low. Which basis is "correct" for
  OHLCV admission is an unresolved semantics question (see
  `odd_lot_residual_adjudication`: 2 confirmed bad-print contracts show
  even lot-filtered extremes need outlier exclusion).
- **Timestamp granularity**: HF `time` has sub-second precision but
  ordering ties are possible; open/close assignment on ties is arbitrary.
- **Lifecycle**: 182/655 keys are `unverified_lifecycle` — ineligible
  regardless of price evidence.
- **Derived, not captured**: these are computed aggregates, not a
  published daily OHLCV bar; admission semantics for derived fields were
  never specified in the contract.

## Recommendation

Keep `DERIVED_OHLCV_FROM_FLOORSHEET_TRADES` as **evidence-only**; do not
admit. If admission is ever desired, the path is:

1. Specify derived-field admission semantics in `V301_MASTER_ADMISSION.md`
   (basis rule: lot-filtered vs raw; outlier exclusion rule).
2. Require a second independent source per key (e.g. NEPSE official
   today-price capture going forward, or broker-summary reconciliation).
3. Re-run `run_exception_admission` with the derived rows as a new
   candidate set only after the release gate defines their tier ceiling
   (suggest Tier C ceiling — single-source derived).

Decision owner: human release gate. `admitted_records` remains 0.
