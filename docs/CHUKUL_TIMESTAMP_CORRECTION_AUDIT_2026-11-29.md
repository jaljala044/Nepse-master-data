# Chukul timestamp correction audit — 2026-11-29

## Finding under test

Q-round methodological note: chukul bar timestamps are `18:15 UTC`,
equivalent to `00:00 NPT` on the **next** calendar day; trading_date must
be `naive UTC date + 1 day`.

## Verification

Sampled `data/staging/chukul_historydata/ADBL.json`:

- `t[0] = 1795716900.0` → UTC `2026-11-26 18:15:00+00:00` → NPT
  `2026-11-27 00:00:00+05:45`.
- Confirms the 18:15-UTC → next-day-00:00-NPT pattern.

## Audit result: no correction needed

Every tool that converts raw chukul `t` values already applies the
equivalent +1-day shift via NPT normalization:

| Tool | Conversion |
|---|---|
| `tools/build_security_master.py` | `datetime.fromtimestamp(ts, tz=NPT)` |
| `tools/chukul_ohlcv_exception_comparison.py` | `tz=NPT` |
| `tools/cross_source_agreement.py` | `tz=NPT` |
| `tools/conflict_official_resolution.py` | `tz=NPT` |
| `tools/ato_archive_arbitration.py` | `UTC + 5:45` timedelta |
| `tools/external_lifecycle_sweep_v2.py` | `UTC + 5:45` timedelta |
| `tools/gap_upgrade_chukul_corroboration.py` | `UTC + 5:45` timedelta |

Downstream consumers (`two_source_consensus`,
`exception_evidence_consensus`, `odd_lot_low_reconciliation`,
`hf_floorsheet_ohlcv_reconciliation`,
`gap_key_floorsheet_ohlcv_derivation`) read precomputed
`date`/`trade_date` columns produced by the tools above — no raw timestamp
parsing.

`tz=NPT` on an 18:15-UTC bar yields next-day 00:00 NPT → trading_date =
UTC date + 1. `UTC + 5:45` yields the identical result. Both formulations
are correct; no tool uses naive UTC date.

## Conclusion

All existing chukul joins already produce the corrected trading_date.
Any **new** tool parsing chukul `t` values must use NPT normalization (or
explicit `UTC date + 1`) — do not use naive UTC date.
