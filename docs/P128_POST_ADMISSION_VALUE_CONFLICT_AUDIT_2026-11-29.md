# P128 — Post-Admission Value-Conflict Audit (2026-11-29)

## Context

The human release gate was applied in `55f3e43`: `evidence/release_admission_2026-11-29.json`
admits **213,051 Tier-A records** (`reviewer: Jaljala`, request sha `40991066…`, approval sha
`d7f770f2…`). This audit verifies the admitted set end-to-end and quantifies residual
value-level disagreements between candidate sources.

## Integrity verification (all pass)

| Check | Result |
|---|---|
| Admitted count | 213,051 = `admitted` field = Tier-A assignment count |
| Duplicate keys | 0 |
| Admitted ⊄ Tier A | 0 (exact set equality on `(security_id, trade_date, price_basis)`) |
| Tier A ⊄ admitted | 0 |
| OHLC sanity on admitted values | 0 H<L, 0 close-out-of-range, 0 non-positive prices, 0 zero/blank volume |
| Open outside [L,H] | 79 keys — expected ATO/prev-close-open signature, already classified |

## Finding: 366 admitted keys carry cross-source OHLCV disagreement

Of the 213,051 admitted keys, **37,699 appear in multiple candidate sets**
(ShareSansar history + NEPSE official overlap). After Decimal normalization,
**35,794 are float-format-only** (e.g. `607` vs `607.0`) and **366 have real
OHLCV differences**:

| Month | Conflicts | Fields differing |
|---|---|---|
| 2026-04 | 362 | open only |
| 2026-07 | 2 | open + close |
| 2026-08 | 2 | open + close |

All 366 are **ShareSansar vs nepse_official** pairs — the same divergence window
previously quantified as 578 official↔archive diffs (568 concentrated in
2026-04). Signature matches the known defect: archive `open` disagrees with the
exchange `openPrice` (in several cases the archive open equals the session low
or the prior close).

## Impact and required policy

`release_admission_2026-11-29.json` admits **keys**, not values — it does not
select which source's OHLCV a downstream consumer receives. For the 366
conflicted keys the delivered value is therefore ambiguous. Recommended
resolution policy (fail-closed, no re-admission needed):

1. **NEPSE official is primary tier** — where `nepse_official` and an archive
   disagree on an admitted key, the official `openPrice`/`closePrice` wins.
2. The 4 non-2026-04 keys (2026-07 ×2, 2026-08 ×2) differ on close as well and
   should be eyeballed before bulk policy application.

Evidence: `evidence/admitted_cross_source_value_conflicts_2026-11-29.{csv,json}`
(366 rows, per-key per-source values preserved; sha `0b61aab4…`). No records were
modified; `admitted_records_changed: 0`.

## Close-conflict arbitration attempt (4 keys)

The 4 non-2026-04 keys differ on `close`:

| Symbol | Date | Official close | ShareSansar close |
|---|---|---|---|
| AHPC | 2026-07-17 | 272.0 | 271.9 |
| SABBL | 2026-07-17 | 914.0 | 902.0 |
| BUNGAL | 2026-08-27 | 542.9 | 540.0 |
| UMHL | 2026-08-27 | 559.9 | 560.0 |

HF floorsheet was checked as a tiebreaker for the two in-coverage dates
(2026-07-17; the archive ends 2026-08-26 so the August keys are out of range).
Floorsheet contract rates contain **both** candidate closes (SABBL traded at
both 914.0 and 902.0; AHPC at both 271.9 and 272.0) but carry **no timestamps**,
so last-trade ordering — and therefore the true close — cannot be recovered.
Close conflicts require tick-level data or an exchange statement; the
`NEPSE_OFFICIAL_WINS` proposal stands as the default pending human review.
