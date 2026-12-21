# P323 — Broker Intelligence Methodology & Delivery Notes

**Base:** `7c87709f` (P322, PR #41) · **Branch:** `p323/broker-consumer-integrity`
**Methodology:** `p322-v3` (unchanged pipeline) + `p323-v1` (consumer layer)

## What P323 adds on top of P322

P322 delivered hardened full-history broker aggregates. P323 adds the
consumer-integrity layer **without re-running the 98.6M-row pipeline**:
all P323 analytics are recomputed from P322's exact Decimal daily
artifacts, replacing P322's float64 window series with exact
integer-micro arithmetic.

| Task | Deliverable | Status |
|---|---|---|
| T01 exact arithmetic | `p323_broker_window_exact_*`, `p323_broker_symbol_window_exact_*`, `p323_window_correctness_*` — int-micro amounts, int qty; float drift cross-check vs P322 | COMPLETE |
| T02 residual ledger | `p323_reconciliation_residual_ledger_*` — 851 DIFF_SAME_LINEAGE dates re-parsed with exact Decimal + eligibility decomposition | COMPLETE |
| T03 identifier integrity | `norm_code_v2` (scientific/fractional/precision-loss safe) + `p323_identifier_integrity_*` | COMPLETE |
| T04 dup/rounding controls | 5,624 conflicting groups quarantined (0 oversized non-quarantined); 2,421 identical keep-first validated (0 field diffs); 520 rounding rows research-only | COMPLETE |
| T05 window correctness | exact windows distinguish calendar vs session coverage; missing sessions = missing, never zero; expected/available counts published | COMPLETE |
| T06 tier isolation | verified ≤ research verified per-field on all 161,868 daily rows; adversarial leakage tests | COMPLETE |
| T07 footprint export | `p323_broker_footprint_*` — 93 brokers, full-history + 1Y/2Y windows, participation, streaks, concentration (top5 21.7% / top10 35.0% / top25 63.0%), confidence flags | COMPLETE |
| T08 scanner contract | `p323_scanner_broker_party_schema_*` + fixture + `docs/P323_SCANNER_INTEGRATION_HANDOFF.md` | COMPLETE |
| T09 sector schema | `p323_sector_membership_schema_*` — effective-dated contract; no approved mapping → sector analytics remain NOT_SUPPORTED | COMPLETE (schema) / BLOCKED (data) |
| T10 broker directory | `p323_broker_identity_register_*` — NEPSE `/brokers` + SEBON lists found but auth-gated/no effective dates → still BLOCKED_EXTERNAL | PARTIAL |
| T11 reproducibility | `p323 verify` — all committed output hashes re-verified; per-year symbol-daily regenerable | COMPLETE |
| T12 handoff | `p323_broker_intelligence_readiness_*` + this doc + scanner handoff | COMPLETE |

## Exact-arithmetic design (T01)

- Amounts: `int` micro-units (×10⁶). All observed turnovers have
  ≤2 decimal places; `to_micro` **raises** on >6dp rather than
  silently rounding.
- Quantities: integral `int` (validated).
- Window analytics are therefore exact; P322 float64 series are
  retained only as the legacy artifact they were.
- `p323_window_correctness` quantifies float-vs-exact drift per
  broker×window (expected <1e-9 relative from float64 rounding).

## Identifier hardening (T03)

`norm_code_v2` rules: `^\d+$` preserved · `^\d+\.0+$` → strip tail ·
scientific notation (`1e2`) **never** expanded · fractional
(`95.5`), dealer ids (`D01`), leading-zero forms (`095`) preserved
raw and remain ineligible. `collision_scan` flags distinct raw forms
collapsing to one code outside the accepted float-zero variant
class. All 161,868 committed daily rows carry canonical `^\d+$`
codes (0 violations).

## Reconciliation residuals (T02)

The 851 `DIFF_SAME_LINEAGE` dates are re-parsed per file with exact
Decimal gross + research-eligible totals and decomposed into
excluded-vs-source difference. Residuals are reported, never forced
to zero; recon-v2 is same-lineage OHLCV reconstruction, not an
independent control.

## Remaining hard blockers (external)

1. NEPSE/SEBON **effective-dated** broker directory — current
   snapshots exist (NEPSE `/brokers` JWT-gated API; SEBON names
   only) but provide no historical effective dates.
2. Authoritative NEPSE rounding + dedup policy (520 research-tier
   rows, 5,624 quarantined groups await policy).
3. Effective-dated symbol→sector master (schema delivered; data
   absent).
4. Independent human review / release-gate sign-off.
