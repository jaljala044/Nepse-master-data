# P137 — NIMB (security_id 132) ticker-reuse boundary attribution

Date: 2026-11-30
Status: **BOUNDARY VERIFIED — review-only; `admitted_records=0`.**

Follow-on to P118/P122/P134. The upstream register was already corrected
(`nepse-elite-ai-scanner-pro` `69e28092`, valid_from 2023-02-23); this
doc closes the remaining internal question — whether Chukul's 3,017-bar
`NIMB` series is cleanly separable into predecessor vs successor
securities.

## Method

`tools/p137_nimb_ticker_reuse_boundary.py` analyses
`data/staging/chukul_historydata/NIMB.json` (Chukul history payload,
SHA-manifested under P119) against the floorsheet transaction tapes
(kaggle 2,678 files + rajeevpaudel lineage), split at the four-archive
first-trade boundary **2023-02-23**.

## Findings — clean boundary

| Check | Result |
|---|---|
| Chukul bars total | 3,017 (2012-01-01 → 2026-11-27 NPT) |
| Predecessor last bar | **2023-01-10** (close 251.0) |
| Successor first bar | **2023-02-23** (open 232.2 / close 216.0) |
| Transition window bars (2023-01-11 → 2023-02-22) | **0** |
| Trading gap across boundary | **44 days** — matches the NIB+MEGA merger transition (joint ops 2023-01-11, listing 2023-02-22) |
| Floorsheet NIMB transactions before 2023-02-23 | **0** across both transaction-level archives |
| Duplicate NPT dates in Chukul series | 0 |

Price regimes corroborate the split: predecessor close median **675.5**
(range 212.2–1208.0, 2,158 bars) vs successor median **195.5**
(range 148.5–281.0, 859 bars).

## Interpretation

The official floorsheet tape is transaction-level: any security trading
under ticker `NIMB` would appear as `,NIMB,` rows. **Zero such rows
exist before 2023-02-23** despite the predecessor's heavy daily volume
(median ~50k–185k shares in its final weeks). The predecessor therefore
did **not** trade under ticker NIMB in the official tape — Chukul's
pre-2023-01-10 NIMB bars are ticker-reuse contamination (the exchange
API retained a prior security's history under the reused symbol).

All 2,158 predecessor bars (2012-01-01 → 2023-01-10) must be attributed
to the predecessor security, not security_id 132. The successor record
(2023-02-23 onward) is uncontaminated and consistent with the corrected
upstream register (`valid_from=2023-02-23`,
`verified_secondary_first_trade_archive_match`).

## Consequences

- NIMB lifecycle status: **no further internal action** — the register
  fix upstream (69e28092) plus this boundary evidence fully resolve the
  P134 "needs identity adjudication" flag once upstream merges.
- Chukul `symbols/NIMB.json` consumers must apply the 2023-01-10 cutover
  or drop pre-boundary bars; the P137 evidence JSON carries exact
  boundary metrics for that filter.
- No floorsheet/lifecycle candidate is affected: the P131 sweep already
  records NIMB `earliest_observed_positive_volume_date=2023-02-23`
  (`EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW` tier).

## Evidence

- `tools/p137_nimb_ticker_reuse_boundary.py`
- `evidence/nimb_ticker_reuse_boundary_2026-11-30.{csv,json}`
- `test_p137_nimb_ticker_reuse_boundary.py` (6 tests)
- Prior: `docs/NIMB_REGISTER_CORRECTION_2026-11-29.md`,
  `docs/P122_EXCHANGE_DAILY_PRICE_AND_NIMB_2026-11-29.md`,
  `docs/P134_LIFECYCLE_DISCREPANCY_ADJUDICATION_2026-11-30.md`
