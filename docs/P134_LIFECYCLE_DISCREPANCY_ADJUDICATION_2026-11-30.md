# P134 — Lifecycle full-tape discrepancy adjudication (RLEL/SAIL/SPL/UNLB/NIMB)

Date: 2026-11-30 · Follow-up to P132 sweep v2 · No register changes.

The v2 floorsheet sweep flagged 5 full-tape symbols whose earliest
contract date diverged from `valid_from`. Adjudication against Chukul
unadjusted OHLCV first bars and register provenance:

| Symbol | valid_from | Tape earliest | Chukul first bar | Verdict |
|---|---|---|---|---|
| RLEL (9324) | 2026-03-29 | 2026-03-26 | **2026-03-29** | valid_from CORRECT. The 03-26 "contracts" are a single placeholder-looking row (1 contract, 10 @ 30.00 = 300, ID `2026032602000001` — round suffix, no Chukul bar) — non-trade artifact, not a debut. |
| SAIL (9301) | 2025-11-23 | 2025-11-24 | **2025-11-24** | **RESOLVED in P138** (`docs/P138_SAIL_TRADING_START_ADJUDICATION_2026-11-30.md`): official classification `tradingStartDate=2025-11-23` + `permittedToTrade=Y` — valid_from is the trade-eligibility date and is primary-verified; zero executed contracts on the debut session is a true zero-trade day, not missing rows. |
| SPL (9147) | 2023-03-05 | 2023-03-07 | **2023-03-07** | valid_from CORRECT — it is the official NEPSE `tradingStartDate` (primary classification notice), not first print. Monday 03-06 absent (holiday period); first liquidity Tuesday 03-07. Lifecycle semantics = trading-start eligibility, preserved. |
| UNLB (9140) | 2023-02-20 | 2023-02-28 | **2023-02-28** | Same as SPL — `tradingStartDate` primary notice; 8-day gap to first print is normal post-IPO illiquidity. |
| NIMB (132) | 2023-02-23 | 2023-01-01 | — | **RESOLVED in P137** (`docs/P137_NIMB_TICKER_REUSE_BOUNDARY_2026-11-30.md`): Chukul tape splits cleanly — predecessor bars end 2023-01-10, zero bars in the 44-day transition window, successor bars begin exactly 2023-02-23; zero pre-boundary NIMB transactions in both floorsheet archives. Pre-2023-01-10 Chukul bars are predecessor-security contamination, not security_id 132. |

## Key semantic clarification

`valid_from` in the lifecycle register means **effective trading-start
date** (primary `tradingStartDate`/listing evidence where available),
which can legitimately precede the first observed print. The floorsheet
sweep measures *first observed contracts* — divergence is expected and
is NOT automatically an error. As of P137/P138 **zero live conflicts
remain**: NIMB's divergence is predecessor-security contamination with
a verified clean boundary, and SAIL's is a primary-verified
zero-trade debut session.

Evidence: sweep v2 CSV `evidence/lifecycle_floorsheet_first_trade_sweep_v2_2026-11-29.csv`;
Chukul first bars from `data/staging/chukul_historydata/{SYM}.json`;
RLEL artifact row from `hf_urekmazino69` + `nepse_historical_zip`
2026-03-26 files (identical single row in both mirrors).
