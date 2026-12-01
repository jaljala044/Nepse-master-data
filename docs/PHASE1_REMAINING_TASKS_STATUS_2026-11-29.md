# Phase-1 status — historical data & reconciliation (2026-11-29)

Status of the 12 remaining tasks against committed evidence. Branch
`research/v301-master-admission` @ `9b44f17`; upstream scanner-pro
`a78748fd`; smc-data `5d8ef37`.

| ID | Task | Status | Evidence / blocker |
|---|---|---|---|
| P01 | 3–5y OHLCV all eligible equities | **DONE (admitted)** | 213,051 Tier-A records admitted via human release gate (`release_admission_2026-11-29.json`); partitions verified/partially_verified/quarantine disjoint & complete |
| P02 | Verify trading-start dates | **PARTIAL — blocked on primaries** | 204/281 verified; 77 unverified need NEPSE primary notices (no public archive has them) |
| P03 | Historical listing/lifecycle register | **DONE to evidence limit** | `security_identity_lifecycle_master_2026-11-29.csv`; NIMB ticker-reuse corrected upstream |
| P04 | Merger/suspension/resumption dates | **PARTIAL** | NIMB merger documented; GBIME/SANIMA entity-continuity + dormant-symbol suspensions need primary notices |
| P05 | Verified exchange calendar | **DONE** | 6,969 rows 1997→2026-11-27, 6,475 verified_open, per-file SHA pins |
| P06 | 3,122 unclassified gaps | **DONE (classified)** | 3,121 keys: 655 missing-OHLCV derived from floorsheet, 815 pre-2024 HLC derived, 1,030 expected no-trade, 621 symbol-absent; derived rows are review-only pending gate |
| P07 | 196,784 repeated candidates | **DONE** | `repeat_pair_adjudication_2026-11-29`: 147,452 calendar-gap / 31,269 suspect-current-non-session / 17,661 both-non-session / 370 unresolved / 32 suspect-prev |
| P08 | Invalid OHLCV records | **DONE (quarantined)** | 1,331 invalid rows ledger-merged upstream; floorsheet audit corroborated 862 exception rows, flagged 5 contradicted (3 new repair candidates in P130) |
| P09 | Conflicting provider prices/volumes | **DONE for known sets** | P4.23 87 conflicts arbitrated via floorsheet VWAP (P129); 366 admitted-key cross-source diffs have NEPSE_OFFICIAL_WINS proposal pending review |
| P10 | Bonus/rights/splits adjustments | **DONE as raw-basis flagging** | Canonical dataset is RAW/unadjusted; `corporate_action_suspect_register_2026-11-29` flags 80 unverified gap events (43 land in admitted Tier-A data) |
| P11 | Source provenance | **DONE** | Evidence manifests SHA-pin every feed; per-file hashes on calendar/floorsheet captures |
| P12 | Publish approved canonical dataset | **PARTIAL — human step** | Tier-A admitted + partitions written; "publish" = release/distribution decision + the 2.9 GB partition outputs are untracked (need release artifact or gitignore decision) |

## Genuinely remaining (all human/external)

1. Primary debut/relisting notices for 77 unverified equities + GBIME/SANIMA continuity rulings
2. Human review of pending proposals: 366-key value resolution, 11+565 open-field repairs, 5 floorsheet-contradicted rows, 80 CA suspects
3. Pre-2014-05 floorsheet coverage (450 exception rows) — no archive exists
4. NEPSE Salter-token capture for index graph endpoints (#134)
5. Distribution decision for the ~2.9 GB verified/partially_verified/quarantine partitions
