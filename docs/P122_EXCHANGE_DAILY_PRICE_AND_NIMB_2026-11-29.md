# P122 — NEPSE daily-security-prices extract + NIMB lifecycle correction

Date: 2026-11-29

## Exchange-primary OHLCV extract

Source: `nepse-elite-ai-scanner-pro`
`data/evidence/raw/nepse/daily-security-prices/2026-11-19_20_24/`
(NEPSE official daily-price endpoint; carries all five OHLCV fields
including opens that the security-history endpoint lacks).

Extracted to `evidence/nepse_daily_security_prices_2026-11-19_24.csv`:
**1,049 rows** — 347 securities × sessions 2026-11-19/20/24 with
open/high/low/close/volume/turnover/prev_close/total_trades and
exchange `securityId` (consistent with the lifecycle register ID space,
e.g. ACLBSL=2790, API=697, HRL=9234). Per-file SHA-256 manifest in
`evidence/nepse_daily_security_prices_manifest_2026-11-29.json`.
Overlap with the exception ledger for those dates: 0 keys (the dated
exceptions are older; HRL 2026-11-19 was an Issue-#4 field conflict,
resolved under P115).

Spot confirmations vs the user's verification: HRL 483/488/480/483.9/
49,184; API 331/334.2/330/331.8/105,340; RHGCL 252.1/259.5/252.1/258/
9,054 — all match.

## NIMB lifecycle correction (upstream)

`nepse-elite-ai-scanner-pro` commit `69e28092` on
`p4114/2024-post-boundary-lifecycle-cohort`: security_id 132 corrected
to `verified_secondary_first_trade_archive_match`, valid_from
**2023-02-23**. Basis: post-merger entity Nepal Investment Mega Bank
(NIB+MEGA joint ops 2023-01-11, listed 2023-02-22); four archives agree
on first trades 2023-02-23; Chukul pre-2023 bars documented as
prior-security ticker-reuse contamination. Prior register dates
(1987/2017) reflected the predecessor entity.

Lifecycle totals: **201 verified / 80 unverified**. Baseline re-pinned
to `69e28092`; `lifecycle_baseline.py` validates clean (0 errors).
