# P138 — SAIL (9301) trading-start adjudication: conflict resolved

Date: 2026-11-30
Status: **RESOLVED — review-only; `admitted_records=0`.**

Closes the last live lifecycle conflict flagged in P134
("secondary notices vs unanimous archive silence on 2025-11-23").

## Primary evidence

NEPSE official security-classification capture
(`nepse-elite-ai-scanner-pro`
`data/evidence/raw/nepse/security-classification/2026-11-28/parsed-classification.json`,
SHA-256 `1b265854c84791236402637fa705f64db3cf569caec367be86f18b4939576164`),
security id 9301:

| Field | Value |
|---|---|
| `symbol` / `isin` | SAIL / NPE494A00002 |
| `securityName` | Shreenagar Agritech Industries Limited |
| `listingDate` | **2025-11-21** (Friday) |
| `tradingStartDate` | **2025-11-23T00:00:00** (Sunday — a normal NEPSE session) |
| `permittedToTrade` | **Y** |
| `instrumentType` | EQ / active |

## Tape evidence (all archives unanimous)

- 2025-11-23 was a full session: kaggle + nepse_historical floorsheets
  carry 75,029 transaction rows; zero `,SAIL,` rows. ShareHub/yonepse
  floorsheet (P121): 0 SAIL contracts.
- First executed trades **2025-11-24**: 25 contracts / 250 shares,
  open 301.70 = Merolagani-reported debut price; identical first bar
  in Chukul, menace, ibliss, srijan, ShareSansar, HF floorsheet.
- NEPSE security-history endpoint has no 2025-11 coverage (window
  starts 2026-10-05) — not usable for the debut session.

## Verdict

`valid_from = 2025-11-23` is **primary-verified correct**: it is the
exchange `tradingStartDate`, the date the security became eligible to
trade — not a claimed first-execution date. SAIL simply executed **zero
contracts on its first eligible session** (2025-11-23, Sunday) and
first printed 2025-11-24. Under the P134 semantic (`valid_from` =
trading-start eligibility, may precede first print), there is **no
conflict and no missing-row defect**: the floorsheet silence is a true
zero-trade session, corroborated by three independent transaction-level
archives plus the official classification.

The secondary notices (SRAN/ShareSansar) that say "first trade
2025-11-23" conflated the trading-start date with first execution —
consistent with P134's listing-date-conflation hypothesis, now proven
by the primary `tradingStartDate` field.

## Recommended upstream follow-up (not applied here)

- Lifecycle register provenance for 9301 could be strengthened from
  `verified_secondary_notice` (sran) to the official classification
  `tradingStartDate` — the capture above is already pinned upstream.
- No register value change required: `valid_from` stays 2025-11-23.

## Evidence pointers

- `docs/P121_SAIL_2025-11-23_FLOORSHEET_2026-11-29.md` — ShareHub
  floorsheet 0-vs-25 contract finding.
- `docs/P134_LIFECYCLE_DISCREPANCY_ADJUDICATION_2026-11-30.md` — prior
  conflict flag (now resolved).
- Floorsheet spot-checks: `data/staging/kaggle_floorsheet/NEPSE_data/
  2025/2025_11_23_floorsheet.csv` (75,028 data rows, 0 SAIL),
  `data/staging/hf_floorsheet/2025-11-23.csv.gz` (0 SAIL).
