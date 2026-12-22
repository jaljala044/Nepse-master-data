# P16–P20 evidence checkpoint — 2026-11-28

P16: CI run 46140596852 passed at 99b2827eda5160eb1e4c6b888c408c0390d87d95.

P17: lifecycle evidence issue nepse-smc-data#82 reports 26 HOLD_UNKNOWN identities and 23,377 repeat pairs on HOLD. No verified effective-dated stable IDs for the 26. Private Drive verification credential unavailable. Do not infer dates or release holds.

P18: read-back of scanner data/reference/nepse_session_calendar.csv blob c5fe82bea1796fd14a004878c1c7178a75c0bf31 found 3,671 unique dates: 3,630 project_accepted_open, 40 verified_closed, 1 verified_exceptional_closed. Positive-open file at SMC commit 56362fb4f65b91fdcca8f50b50e53ad80e703649, reference/nepse_positive_open_sessions_2025-11-26_2026-11-25.csv blob 470d73d3409cded70cb603f4d9aeca28237c7e5b, contains 228 unique dates, all in baseline and none in closures. Calendar adapter preserves tiers. Source bytes are not copied into master repository. Adapter execution on pinned bytes and new CI remain to be checked.

P19: 1,339 exception ledger (scanner PR #179 artifact 15230269033), separate 1,368 invariant flags (SMC #56), 196,784 repeated candidates (scanner #5, artifact 14985599288), 23,377 unresolved pairs (SMC #82). Inventories overlap; never sum them or assume absent matches prove clearance. Full normalized row-level joins not executed; retain holds.

P20: pinned equity snapshot verified in prior batch, 281 unique current IDs/symbols. Full OHLCV dry run not executed: actual normalized lifecycle, quarantine and source-record manifests incomplete. Zero admitted records; do not represent zero reviewed rows as a successful full dry run. No production release or raw edits.
