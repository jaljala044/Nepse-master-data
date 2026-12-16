# P270 — Independent audit of P267 PR #18

**Audit date:** 2026-12-16  
**Audited PR:** #18, head `8c0f1a504a2846a2c0395c71122e2e4c548fec36`  
**Intended P266 base:** `p256/gap-inventory-2015-2016` at `dd0dadf56e6625c30e38b428ce724234d5de6e14`

## 1. Ancestry and base discrepancy

PR #18 targets `research/v301-master-admission` at `04bed771404051aab731071d5f8064714fab24ae`. Comparing that base with the intended P266 commit shows a diverged history (10 commits ahead, 1 behind; merge base `4f95e4ca5208cf943684357dc712e1efaba4a0c1`). PR #18's head itself is one commit ahead of the intended P266 commit. This is a target-base error, not evidence that the P267 scan commit lacks P266 ancestry.

The original PR #18 is left unchanged. This audited branch preserves its exact head as the parent and targets the P266 branch directly; no force-push, rebase or merge was performed.

## 2. Candidate-ledger audit

Pinned source: `evidence/p267_local_archive_candidates_2026-12-01.csv` (Git blob SHA-1 `5634205579f990f4a4cd7a6d823d133d979ae14c`).

Independent structural inspection found:

| Check | Result |
|---|---:|
| Candidate rows | 5,762 |
| Exact target dates | 13 |
| Unique candidate paths | 872 |
| Unique SHA-256 payloads | 358 |
| Rows with malformed SHA-256 / path / byte size | 0 |
| FS_DATE_MISSING dates | 7, all `NOT_FOUND` |
| SESSION_NO_BARS dates | 6, all `RECOVERED` |

For each of the six SESSION_NO_BARS dates, the ledger contains six positive floorsheet candidates. Each has `arith_checked == rows_for_date`, `arith_bad == 0`, and `dup_contract_ids == 0`; these are the candidates used for the symbol-overlap cross-check. The later P269 raw-byte verification independently confirms the six files: five `RECOVERED`, one `PARTIAL` because of the preserved LBL empty-seller exception (contract `201502262500358`). That exception is not silently repaired.

For each of the seven FS_DATE_MISSING dates, the ledger contains six floorsheet-kind candidates but zero positive transaction rows. The P269 and P321 ledgers later confirm one 61-byte header-only placeholder per date and `MISSING_FLOORSHEET_ALL_SOURCES`. No date is classified as no-trade.

## 3. Code findings and corrections in this branch

1. **Date-token undercoverage:** the original scanner searched only `YYYY-MM-DD`, `YYYY_MM_DD`, `YYYYMMDD` in filenames and additionally `YYYY/MM/DD` in content. The report's claim that it searched `DD-MM-YYYY`, `DD/MM/YYYY`, `MM-DD-YYYY`, `YYYY.MM.DD`, etc. was overstated. The audited scanner now searches those forms; ambiguous locale-formatted row dates fail closed as unvalidated rather than being guessed.
2. **OHLC geometry:** the original check only enforced `high >= low` and positive values. The audited scanner also enforces `high >= max(open, close)` and `low <= min(open, close)`; malformed numeric OHLC rows are counted as defects.
3. **Arithmetic parse failures:** the original parser silently skipped non-numeric quantity/rate/amount values. The audited scanner counts every row requiring arithmetic and counts parse failures as arithmetic defects.
4. **Floorsheet cross-check qualification:** the original OHLCV recovery decision used symbol sets from any floorsheet candidate. The audited scanner uses only floorsheet candidates whose row count is fully arithmetic-checked and whose arithmetic and contract-ID duplicate checks pass. Missing required metrics produce `PARTIAL`, not `RECOVERED`.
5. **Missing schema:** a CSV without a date column or a candidate with no contract-ID field can no longer be treated as a fully validated recovery.

Nine additional regression tests were added to the original 17, covering alternate date tokens, ambiguous date parsing, numeric parse failures, full OHLC geometry, and validated floorsheet cross-check requirements.

## 4. Remaining hard blocker

The original scan's private staging roots (including `/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/staging`) are not mounted in this execution. Therefore the corrected scanner has **not** been rerun over the 45,046-file archive tree. The existing 5,762-row candidate ledger and 2026-12-01 report remain historical outputs from the pre-audit scanner and do not prove coverage of the newly added date formats or corrected validation rules.

Required before final acceptance: run the audited scanner on the original authorized staging roots, regenerate the candidate CSV/JSON/report, compare all 13 date dispositions against the current P269/P321 evidence, and capture exact-head hosted CI. Until then this is `AUDIT_PATCHED_RESCAN_REQUIRED`, not a claim of full acceptance.

`admitted_records=0`; `production_activation=false`.

## 5. Severity and finding ledger

The machine-readable finding ledger is `evidence/p270_pr18_audit_findings_2026-12-16.csv` and the structured summary is `evidence/p270_pr18_audit_findings_2026-12-16.json`. Findings F01–F07 are corrected in PR #123. F08–F09 remain blockers tracked in follow-up issue #127; F10 records that CodeRabbit review was skipped on the non-default base.

**Exact-head validation:** PR #123 head `e91475899384074cbfb6b64b6126d89f2539aa8f`, Master admission checks run #641, 615 tests passed and `py_compile` passed. This validates the audited code, not the unavailable private archive rescan.
