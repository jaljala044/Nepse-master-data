# P136 — P131/P2 row-level exception ledger + kaggle floorsheet coverage audit

Date: 2026-11-30 · Repo: `Nepse-master-data` · `admitted_records=0` — review-only.

Tools: `tools/p131_contract_exception_ledger.py`,
`tools/kaggle_floorsheet_coverage_audit.py`
Evidence: `evidence/p131_contract_exception_ledger_2026-11-30/`,
`evidence/kaggle_floorsheet_coverage_audit_2026-11-30/`

## 1. Row-level contract exception ledger (P2-03/04/05)

Scanned **all 91,589,060 data rows** across the 2,678 staged kaggle
floorsheets (every symbol, not just the 281 equities). 81,658 exception
rows emitted to `exception_rows.csv` with file SHA-256 pins. This is the
whole-tape complement of the sweep's candidate-scoped
`contract_exception_ledger.csv` (409 rows, `8cb8a3a`).

| Exception | Rows | Concentration | Verdict |
|---|---|---|---|
| AMOUNT_ARITHMETIC_MISMATCH | 2,912 | 2014 (1,729), 2020 (978), 2015 (204), 2018 (1); 181 files | `amount ≠ qty×rate` beyond 0.01 NPR. Diffs are systematic (e.g., NBF1 2014-05-05: qty 2,997 × 12.00 → expected 35,964, amounts 35,914–35,514) — consistent with **multi-price fills where the Rate column is not the uniform execution price** (VWAP semantics, cf. P129 arbitration). Not random corruption. |
| CONTRACT_ID_DATE_PREFIX_MISMATCH | 36,043 | exactly 3 files | See §2 — two mislabeled files + one degenerate-ID file. |
| CONTRACT_ID_DUPLICATE | 2,557 pairs / 38,325 extra occurrences | 2023-02-16 = 35,042 of them | Dominated by the degenerate-ID file (every row shares `2023020000000000`). Outside that file, duplicates are small scattered groups (top non-degenerate date: 2025-02-10, 816). |
| BROKER_CODE_SYNTAX_FAIL | 36,170 field-fails / ~36k rows | 2021–2023 | **`D01` broker code** — 36,031 occurrences of a single non-integer code introduced ~2021. Already documented in `evidence/dataset_parquet_manifest.json` ("broker_number D01 beyond default sample") → legitimate format variant, not corruption. Residual ~139 rows are blank broker fields on malformed/blank rows. **Zero impact on sweep tiers** — no FAIL-tier row has `broker_syntax_rows < contracts`. |
| CONTRACT_ID_UNPARSEABLE | 3,670 | 2018-12-17 = 3,650 | That file uses a small sequential ID scheme ("96", "662", …) — an alternate ID namespace, not corruption; remaining ~20 rows sporadic. |
| MALFORMED_NUMERIC / NONPOSITIVE_OR_INVALID | 152 / 154 | scattered | Blank/truncated rows inside files (e.g. footer artifacts); tiny population. |
| ROW_DATE_MISMATCH | 0 | — | Row date field always equals file date. |

## 2. Kaggle floorsheet coverage audit vs rajeevpaudel raw

Compared equity symbol sets (281-symbol master) and row counts for all
2,353 dates present in both lineages (`data/staging/rajeevpaudel_floorsheet_raw`
is the upstream scrape the kaggle mirror derives from).

| Class | Dates | Meaning |
|---|---|---|
| COMPLETE_MATCH | 2,205 | no missing equity symbols, row ratio ≥ 0.95 |
| SYMBOLS_MISSING | **116** | ≥1 equity symbol traded in rp absent from kaggle file — true truncation/partial scrape |
| ROWS_UNDERCOUNT | 29 | same equity symbol set but <95% of rp rows |
| WRONG_CONTENT | 3 | see below |
| KG_ONLY / RP_ONLY | 325 / 48 | single-lineage coverage (not proven defective) |

**7,802 missing equity-symbol rows** enumerated in `missing_equity_symbols.csv`.
Severe cases: 2021-05-30 (73/218 symbols — ADBL, CBBL, EBL missing),
2023-12-04 (34/291), 2020-12-29 (2,977 vs 37,845 rows), 2020-09-17
(1,493 vs 52,783). Missing sets are always a **subset** of rp symbols —
consistent with paginated scrape truncation, not scope difference
(verified: on COMPLETE_MATCH dates the equity symbol sets are identical).

### Proven mislabeled files (WRONG_CONTENT)

- **`2019_10_31_floorsheet.csv` and `2020_11_04_floorsheet.csv`** — both are
  the *same 500 contract rows*, with contract IDs stamped `20260420…`
  (scrape date). Row-level proof: every (qty, rate, amount) tuple in both
  files is a subset of the genuine `2026_04_20_floorsheet.csv`. Prices
  match 2026-04-20 (SHIVM ~681, CIT ~1785, HDL ~1160) and contradict
  rajeevpaudel's real 2019-10-31 tape (SHIVM ~490, HDL ~1457). The true
  sessions are covered by rp (3,595 / 24,012 rows) — the kaggle files are
  **wrong-date duplicates of a 2026-04-20 slice**, not the labeled sessions.
- **`2023_02_16_floorsheet.csv`** — all 35,043 rows carry the degenerate
  ID `2023020000000000`; the rajeevpaudel file for the same date is also
  empty (1 row, same ID). Content plausibly real but **contract-ID
  uniqueness is void** on this date in both lineages.

### Impact on the P131 sweep

(Sweep regenerated again in `8cb8a3a` — stricter official-control equality;
1 candidate remains. Audit window-impact was recomputed against that CSV;
numbers below are current.)

- `earliest_observed_positive_volume_date = 2019-10-31` for **56 equities**
  is a false observation from the mislabeled block (all independent
  archives — chukul/sharehub/srijan/zeuton — agree their first trades are
  2020–2025; lifecycle `valid_from` all postdate 2019). All 56 sit in
  `FLOORSHEET_CONTRACT_VALIDATION_FAIL`, so **no proposal was harmed** —
  but the observed-date field is corrupted for those rows.
- 108 of 269 sweep candidate windows contain ≥1 defective kaggle date
  (`sweep_window_impact.csv`): 33 WRONG_CONTENT, 1,027 SYMBOLS_MISSING,
  297 ROWS_UNDERCOUNT date-inclusions (a window can contain several).
  `floorsheet_file_availability`/`valid_contract_coverage` treat these
  files as complete sessions → **coverage claims are overstated** on
  affected windows; `historical_lifecycle_coverage_complete` should be
  re-evaluated with defective dates excluded or re-sourced.
- Session aggregates (`session_stats`) for defective dates are polluted:
  2019-10-31/2020-11-04 carry 500 wrong-date rows each; truncated dates
  understate contracts/volume/turnover vs official controls.

### Per-symbol hidden-first-trade suspects

`tools/p136_hidden_first_trade_suspects.py` joins the audit with the sweep
rows: **21 equities** have a defective date inside their coverage window.

- **5 `FALSE_LATE_FIRST_TRADE_POSSIBLE`** — the symbol traded in the
  rajeevpaudel lineage on a date where the kaggle file omitted it
  (GLH 2021-03-16, GMLI 2025-02-09/10, KSBBL 2017-09-12, MLBSL 2021-03-16,
  TSHL 2023-08-13): a genuinely earlier first trade could be invisible.
- **16 `OBSERVATION_POLLUTION_ONLY`** — window contains a mislabeled-file
  date; their own observations aren't affected but session aggregates are.
- **0 proposal rows affected** — the sole remaining candidate (SYPNL
  2025-12-10) has a clean window.

Evidence: `hidden_first_trade_suspects.{csv,json}` +
`test_p136_hidden_first_trade_suspects.py` (5 tests).

## 3. Disposition (fail-closed — nothing admitted)

- Row-level ledgers resolve P2-03/P2-04/P2-05 as far as local evidence
  allows; statuses updated in `p131_contract_exception_review_2026-11-30.csv`.
- Recommended upstream actions (scanner-pro, not applied here):
  quarantine the two mislabeled 2026-04-20-slice files and the
  degenerate-ID 2023-02-16 file from contract-tape consumers; treat the
  116 SYMBOLS_MISSING + 29 ROWS_UNDERCOUNT dates as partial-coverage in
  any completeness claim; accept `D##` broker codes as a valid format
  variant pending broker-master evidence.
- The 56 false `earliest_observed` rows should be re-derived after the
  defective files are quarantined (their true first floorsheet dates are
  later and already corroborated by independent archives).
