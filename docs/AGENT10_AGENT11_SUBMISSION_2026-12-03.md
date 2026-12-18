# Agent 10 → Agent 11: final acceptance evidence submission

Date: 2026-12-03 · Branch: `agent10/final-authenticated-correction-integration`
Baseline frozen: `3f5ea72fd5e6ecc4fede071b6a47c61ac5141de8`

## Status summary (strict)

| Task | Status |
|---|---|
| T01 authenticated admission integration | INTEGRATION_PASS (synthetic) / BLOCKED_EXTERNAL (real owner keyring) |
| T02 missing original values (66) | READY_FOR_INDEPENDENT_REVIEW — permanent restriction documented; zero authorized overlap found |
| T03 21 invalid-geometry | READY_FOR_INDEPENDENT_REVIEW — all ORIGINAL_CANDLE_INVALID, no invented values |
| T04 integrity audit | READY_FOR_INDEPENDENT_REVIEW — 0 value mismatches after v5 provenance rebind |
| T05 downstream consumer integration | SYNTHETIC_TEST_PASS (canonical fixture) / BLOCKED_EXTERNAL (production consumers) |

## Exact-head evidence

- **Ledger v5:** `evidence/agent10_correction_request_ledger_v5_2026-12-03.{csv,json}`
  - 1,489 rows · REVIEW_READY 1,418 / INCOMPLETE 65 / PRE2015 6
  - value_binding: PRIMARY 1,430 / REBIND_SINGLE_SOURCE 58 / VALUE_UNVERIFIED 1
  - unadjusted-series identity enforced; adjusted-only and ambiguous matches rejected
- **Consumer v3 (→v5):** `evidence/agent10_downstream_execution_v5_2026-12-03.json`
  - STAGED 1,397 / INVALID_GEOMETRY 21 / INCOMPLETE 65 / REFERENCE 6 — reconciles exactly
- **Integrity audit v5:** `evidence/agent10_integrity_audit_v5_2026-12-03.json`
  - originals 1,488 verified_raw + 1 unresolved; replacements 1,489 VERIFIED_BYTES
- **Synthetic v5 integration:** `evidence/agent10_v5_synthetic_integration_2026-12-03.json`
  - vendored Agent 8 @ `ce766ce1`/`7291ce1` tools; gate admitted 8 fixture records;
    canonical build ok; 5/5 corrected values in canonical; exclusions verified;
    rollback + tamper-detection exercised
- **Authenticated gate suite:** `test_agent10_authenticated_gate.py` — 12/12
  (missing/pending/plaintext/forged/expired/revoked/out-of-scope/missing-keyring/
  record-binding/evidence-binding/unrelated-correction/valid-synthetic)
- **Real repo proof:** `canonical_release build` on actual repo fails closed —
  legacy 213,051 keys cannot influence canonical corrections.

## Reproduce

```
python3 -m unittest discover            # full suite
python3 tools/agent10_ledger_v5_provenance.py
python3 tools/agent10_downstream_consumer_v3.py
python3 tools/agent10_integrity_audit.py
python3 tools/agent10_synthetic_v5_integration.py
python3 -m unittest test_agent10_authenticated_gate test_agent10_ledger_v5_provenance
```

## Known defects (upstream, reported not fixed)

- `operator_sign.py keygen` crashes when `--scope` omitted.
- Sign-gate CLI rejects already-expired `--expires-at` at signing time.

## Blockers (human/external, unchanged)

Real owner p166.v1 approval + keyring · PR merges · primary NEPSE notices ·
official OHLC backfill · production-path consumers await real admission.

No self-approval, no production activation, no fabricated values.
