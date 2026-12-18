# Agent-8 turnover source integrity hardening

The Agent-8 turnover advancement and successor-qualification tools consume staged floorsheet and official daily evidence. They must never turn missing or malformed transaction amounts into zero or partial source totals.

## Changes

- Decimal parsing accepts only finite values; missing, malformed, NaN, and infinite values remain invalid.
- Required transaction amounts and ledger totals use an explicit fail-closed parser.
- CSV source aggregation rejects a symbol/date subtotal if any included transaction amount is invalid; it no longer silently skips that row and emits a partial sum.
- Rows with an amount but no symbol/date key are rejected rather than silently omitted.
- Official daily JSON corruption and invalid payload structure fail the advancement run instead of being treated as an empty source.
- Transaction-level comparisons no longer downgrade malformed captures to empty dictionaries; only genuinely absent files remain absent evidence.
- Chukul successor-qualification payloads must be lists of objects, and every matched transaction amount must be finite.
- Final rounding packaging reports `ROUNDING_EXPLAINED` only when Kaggle, Chukul, and HF all provide finite sums; missing, corrupt, or invalid sources force `ROUNDING_UNRESOLVED` rather than being excluded from the comparison.
- APHL official packaging reports PASS only when the official monthly sum exactly matches the ledger, the official rows are present, and the capture-only transaction is absent; otherwise it remains HOLD.

## Verification

Run:

```sh
python3 -m unittest test_a8_turnover_source_integrity
python3 -m unittest discover -p 'test_*.py'
python3 -m py_compile *.py tools/*.py
```

Tests use synthetic temporary fixtures only. They do not read, modify, or promote private staging data. All outputs remain research-only; `admitted_records=0`.
