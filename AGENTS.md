# Nepse-master-data — agent notes

Research-only master-admission repo for NEPSE V3.01. Branch
`research/v301-master-admission`. **Admission is fail-closed: `admitted=0`
until a human-signed `evidence/release_gate_approval.json` exists.**

## Verify

- Tests: `python3 -m unittest discover` (~655 tests, ~13 min)
- Local runs on this machine need two environment corrections or 22 tests
  fail for environmental (not code) reasons:
  - `TMPDIR` must be on a hardlink-capable filesystem. The capture-intake
    publication primitive is `os.link` (no-clobber by design; do NOT add a
    rename fallback). The agent TMPDIR under `tools/devin/tmp` is on the
    exFAT `/Volumes/Untitled 2` volume which lacks hardlinks — use e.g.
    `TMPDIR=/tmp/npse-test-tmp`.
  - `HGA_TURNOVER_WORKTREE=/Volumes/Untitled 2/NEPSE/md-a3-turnover-wt` so
    `test_overlay_sha256_pin` resolves the pinned overlay CSV (CI sets the
    equivalent via `.hga-producer`).
- Baseline: `python3 lifecycle_baseline.py --manifest evidence/pr469_baseline_manifest.json --root .`
- Admission rerun: `python3 tools/run_exception_admission.py --root . --stamp 2026-11-29`
- Release-gate request: `python3 tools/release_gate.py request --root . --stamp 2026-11-29 --tiers evidence/exception_admission_tiers_2026-11-29.json`

## Key facts (do not re-derive)

- Upstream pin: `jaljala044/nepse-elite-ai-scanner-pro` PR #469 head,
  currently `855013e7` (see `evidence/pr469_baseline_manifest.json`).
- Chukul bar timestamps are 18:15 UTC = next-day 00:15 NPT →
  trading_date = UTC date **+1 day**.
- Calendar: Sun–Thu week; 5 formerly-missing sessions promoted upstream
  (2012-09-27, 2013-03-03, 2014-02-05, 2014-03-13, 2016-09-04).
- Chukul publishes phantom duplicate bars on 5 non-session dates
  (2015-02-19, 2015-12-04, 2015-12-25, 2019-03-09, 2021-03-08) — see
  `docs/CHUKUL_PHANTOM_DATE_INGEST_FILTER_2026-11-29.md`.
- ShareSansar history fabricates ~79k non-session bars — Tier D already.
- Zeuton replicates ShareSansar-lineage artifacts (ATO open-carry,
  invalid geometry) — not independent evidence.
- All OHLCV archives (chukul, menace, aabishkar2/zeuton, sharehub_ltp,
  sharesansar_history) return byte-identical bars — they are ONE
  lineage (NEPSE history API). Only transaction-level floorsheets are
  independent evidence.
- CSV floorsheet lineage (kaggle/rajeevpaudel/nepse_historical)
  systematically omitted HLBSL before 2023-07-23 (P139); NIMB pre-2023
  Chukul bars are predecessor-security contamination (P137); defective
  kaggle dates hid 5 earlier first trades (P140 corrections).
- Staged raw data lives in `data/staging/` (gitignored, ~6 GB).
  Floorsheet sources: kaggle (2014-05→2026-04), hf (2024-01→2026-08),
  yonepse gaps+tail, mazinod13, samir, nepse_floorsheet_monthly.
- Tier report: A 213,051 / B 35,400 / C 124,290 / D 153,607 of 526,348.

## Conventions

- Evidence files: `evidence/<name>_<stamp>.{csv,json}`; docs in `docs/`;
  tools in `tools/`; regression tests `test_*.py` at repo root.
- Every evidence artifact must carry `admitted_records: 0` semantics —
  review-only unless release-gated.
- Commit style: short imperative subject + Devin trailer.
