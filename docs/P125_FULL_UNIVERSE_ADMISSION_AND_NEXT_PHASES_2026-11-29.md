# P125 — Full-universe admission run + next-phase backlog

Date: 2026-11-29
Upstream baseline: `d72003a9` (lifecycle 204 verified / 77 unverified;
session calendar extended to 1997, 6,964 rows / 6,470 verified_open).

## Completed this phase

1. **Lifecycle promotions**: NMFBS (2017-02-08), AHPC (2009-11-25),
   MPFL (2012-02-12) → `verified_secondary_first_trade_archive_match`.
   Lifecycle 200→**204 verified / 77 unverified**.
2. **GBIME/SANIMA/ADBL/ALICL analysis**: entity-continuity ambiguity
   documented (P123); ADBL/ALICL have zeuton dissent → HOLD.
3. **Session calendar extension**: 3,080 HF-index sessions promoted to
   `verified_open` upstream (`13127481`); coverage from 1997-07-20.
4. **Full-universe committed admission run**: per-set candidate files
   (exception_ledger 1,329 + sharesansar 235,007 + chukul 272,941 =
   **509,277 rows**) with repeats feed joined (148,885 endpoints) and
   extended calendar. Result: **213,420 Tier A / 159,903 Tier C /
   135,954 Tier D**, admitted = 0.
   - vs prior staging run: Tier C halved (373k→160k) as pre-2012 dates
     left `session_not_verified_open`.
   - All artifacts under GitHub's 100 MB limit via per-set files.
5. **Release gate request regenerated** binding the new tier report +
   per-set assignment hashes (`50058b0a…`); `apply` still fails closed
   with admitted=0 until a human approval artifact exists.

## Next 10 priority tasks (backlog)

1. Human release-gate approval → first admitted set (Tier A, 213,420).
2. Rerun `tools/two_source_consensus.py` against the refreshed evidence
   feeds; reconcile PASS set with Tier A.
3. ADBL/ALICL: obtain zeuton-vs-aabishkar2 first-date adjudication
   (single dissenting archive) → possible promotion.
4. GBIME/SANIMA: primary listing/continuity notice to resolve
   entity-boundary question.
5. Remaining 77 unverified: per-symbol primary-evidence package
   (`docs/P2_UNVERIFIED_EVIDENCE_PACKAGE_2026-11-29.md` exists — extend
   with exchange daily-price endpoint coverage where dates allow).
6. FAIL-72 exception keys: Merolagani/NEPSEAlpha spot-checks or
   broker-summary evidence for 2015–2018 coverage gap.
7. BGWT contract `2025072801025823` trade-type lookup (broker/NEPSE
   contract registry).
8. 19 Nov 2026 floorsheet completeness diff vs exchange daily-price row
   count (347 securities).
9. Extend NEPSE daily-security-prices capture backward/forward via the
   upstream capture workflow for more primary-tier sessions.
10. Wire `nepse_ato_semantics` field-level resolution into admission for
    the 21 REVIEW_REQUIRED exception keys (P1_P10 item 5 follow-on).
