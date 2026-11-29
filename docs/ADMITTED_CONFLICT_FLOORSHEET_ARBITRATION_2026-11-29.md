# Admitted cross-source conflict arbitration — floorsheet tape — 2026-11-29

366 admitted Tier-A keys where `nepse_official` and `sharesansar_history`
carry different OHLCV (362 open-field in the 2026-04 window, 4 close-field
in 2026-07/08) were arbitrated against the exchange floorsheet tape
(`data/staging/hf_floorsheet`, SHA-pinned manifest).

## Result

| verdict | keys |
|---|---:|
| OFFICIAL_CORROBORATED (tape first/last print matches official) | **364** |
| NO_FLOORsheet_FILE (2026-08-27 beyond HF snapshot) | 2 |

- Every arbitrable conflict resolves **in favour of nepse_official** —
  the `NEPSE_OFFICIAL_WINS` resolution proposal is tape-verified, not just
  policy.
- The archive-side values are systematically wrong in this window:
  srijan/zeuton/sharesansar opens are identical to each other (shared
  lineage) and diverge from the tape first print — e.g. DHPL 2026-04-24
  tape first 300.00 = official (archives 307), DLBS 1300.00 = official
  (archives 1309), GBBL 402.40 = official (archives 411).
- The 2 uncovered keys (BUNGAL/UMHL 2026-08-27 close) remain flagged in
  `admitted_close_conflicts_third_source_check_2026-11-29.json` for
  primary settlement verification.

Evidence: `evidence/admitted_conflict_floorsheet_arbitration_2026-11-29.{csv,json}`,
`tools/admitted_conflict_floorsheet_arbitration.py`. Review-only;
admitted_records=0.
