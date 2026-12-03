# P323 — Scanner Integration Handoff (Agent 2 / V3.1 PR #542)

**Status:** research-only · `admitted_records=0` · `production_activation=false`
**Producer:** `tools/p322_broker_intelligence_hardening.py` +
`tools/p323_broker_consumer_integrity.py` (methodology `p322-v3` / `p323-v1`)

## What the scanner receives

Party-grain broker observations compatible with
`backend/app/footprint_features.py::broker_footprint_features`
(V3.1 PR #542 footprint component). Fixture:
`evidence/p323_scanner_party_fixture_2026-12-03.csv`
Schema contract: `evidence/p323_scanner_broker_party_schema_2026-12-03.json`

## Field contract

| Field | Type | Semantics |
|---|---|---|
| `trade_date` | ISO date | point-in-time session date |
| `symbol` | string | uppercase NEPSE symbol |
| `side` | `buy`/`sell` | party side of the aggregate |
| `amount` | decimal string | turnover in NPR (exact, ≤2dp observed) |
| `quantity` | decimal string | integral shares |
| `identity_status` | enum | **always `unmapped`** until a verified broker directory exists |
| `broker_entity_id` | null | MUST be null while `unmapped` |
| `source_broker_code` | string | raw numeric broker code |

## Grain note

Rows are **aggregates** at `trade_date × symbol × broker_code × side`
grain (not per-contract). Mathematically compatible — the consumer
sums amounts/quantities — but `contract_party_count` semantics in
the scanner will count aggregate observations, not individual
contracts. If per-contract grain is required later, the pinned
floorsheet inputs (SHA-256 in `p322_broker_export_manifest`) allow
regeneration.

## Unavailable-data behavior

- Dates without floorsheet coverage emit **no rows** — the scanner's
  coverage denominators then reflect observed data only.
- `verified_exceptional_open` sessions (e.g. 2020-05-12/13) are
  session-ineligible and emit no rows.
- Files with degenerate transaction ids (2023-02-16, 2024-12-19)
  are quarantined wholesale — no rows.

## Identity rule (hard requirement)

All 93 observed broker codes are `UNVERIFIED_CODE_ONLY`. Consumers
MUST map them to `identity_status="unmapped"`,
`broker_entity_id=null`. Promoting any code to `verified` requires
the effective-dated NEPSE/SEBON member directory (see
`p323_broker_identity_register_2026-12-03.json` — currently
BLOCKED_EXTERNAL; NEPSE `/brokers` page exists but its API is
JWT-gated and provides no historical effective dates).

## Do NOT

- Infer beneficial ownership, operator identity, or manipulation
  from broker aggregates.
- Merge `D01`-class non-numeric dealer identifiers into the numeric
  broker space.
- Treat research-tier rows (incl. 520 rounding-pending contracts)
  as verified-tier.
