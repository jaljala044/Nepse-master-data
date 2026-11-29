# Tier B/C/D promotion review — post-release-gate — 2026-11-29

After the human gate admitted 213,051 Tier-A records, this review
quantifies what blocks every non-admitted row (gate-design reasons
removed):

| tier | rows | sole remaining blocker |
|---|---:|---|
| C | 123,272 | lifecycle evidence missing |
| C | 594 | session not verified open |
| B | 35,400 | lifecycle evidence missing (research grade) |
| D | 24,724 | **repeats quarantine only** |
| D | 2,754 | invalid OHLCV only |
| D | 1,144 | dup key + missing evidence |

## Promotion candidate sets (priority order)

1. **D repeats-only (24,724)** — session + lifecycle clean; quarantined
   solely on adjacent-identical suspicion. Needs repeat-adjudication
   clearance review; smallest evidence gap, largest clean subset.
2. **D invalid-OHLCV-only (2,754)** — field-repair pipeline (FAIL-72
   pattern) can produce proposals.
3. **C lifecycle-only (123,272) + B (35,400)** — all blocked on the same
   lifecycle-evidence gap as the 77 unverified equities; external
   notices required.
4. Any promotion requires a **new release-gate cycle** — the current
   approval is hash-bound to the existing tier report.

Evidence: `evidence/tier_bcd_promotion_review_2026-11-29.json`.
Review-only; admitted_records=0.

## Update — repeats-only D subset is phantom-driven

Follow-on join of the 24,724 repeats-only D keys against
`repeat_pair_adjudication`: 24,722 have exclusively non-session repeat
neighbors (phantom ShareSansar carry-forward bars). The nsfilter
(`require_open_session`) variant eliminates those neighbors, so this
subset's sole blocker is an ingest artifact, not a data defect — see
`docs/REQUIRE_OPEN_SESSION_VARIANT_2026-11-29.md`.
