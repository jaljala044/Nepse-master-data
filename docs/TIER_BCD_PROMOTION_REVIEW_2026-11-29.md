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

## Update — repeats-only D subset stays quarantined under nsfilter

Follow-on verification against the shadow admission run
(`data/staging/nsfilter_run/`) disproved the pair-level hypothesis:
the 24,722 repeats-only keys remain `D_QUARANTINED` because
`repeats_quarantine_match` is driven by the pinned repeats inventory
artifact, not recomputed neighbor pairs. Clearing them requires
re-adjudication of the inventory join itself — tracked as a separate
upstream task, not an nsfilter side-effect.
