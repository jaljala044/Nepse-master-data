# P131 lifecycle first-trade sweep methodology (final corrections)

Source contract tape: `data/staging/kaggle_floorsheet/NEPSE_data` (2678 files, archive_start=2014-05-05). Eligible universe: `security_master/security_master.csv` equities (281). Floorsheets are processed in validated chronological order (`file_date` must parse as a real YYYY-MM-DD date). Multiple files for the same session are merged for the candidate date and counted (`candidate_session_file_count`/`candidate_symbol_file_count`); duplicate contract IDs across files fail `unique_contract_ids`. Unreadable, undecodable, invalid-date, schema-mismatch files and malformed/nonpositive/short rows are counted in `exception_accounting` and `floorsheet_file_exceptions.csv` — nothing is silently skipped.

Contract validation uses `Decimal` arithmetic only: quantity must be a positive integer, rate a positive finite Decimal, amount finite with `|amount - qty*rate| <= 0.01` NPR (exchange publishes Amount = Quantity x Rate; observed residual is 0.0). Buyer/seller must parse as integer broker codes in 1..999 — this is **syntax-only** validation (`broker_identity_status=SYNTAX_ONLY_UNVERIFIED`) unless effective-dated broker identity evidence is staged (`security_master/broker_master.csv`), in which case `EFFECTIVE_DATED_VERIFIED` is reported per row.

Session status joins `calendar/trading_calendar.csv`; duplicate calendar dates with conflicting statuses are marked `calendar_conflict` and never treated as verified open. Security identity duplicates (security_id/ISIN) and inverted lifecycle intervals are flagged in `input_validation_issues` and block proposals.

Independent archives are hashed and parsed from the same immutable bytes (`independent_source_hash_manifest.csv`). Agreement is counted by **upstream publisher lineage** (`SOURCE_LINEAGE` + `evidence/p131_source_lineage_2026-11-30.json`): chukul=`chukul_historydata`, sharehub_ltp=`sharehub_nepal`, and sharesansar/zeuton/srijan all=`sharesansar_lineage` (documented shared upstream). menace=`unverified_lineage` never counts. A proposal requires >=2 distinct known independent lineages agreeing with the floorsheet earliest observed positive-volume date.

Session status joins `calendar/trading_calendar.csv`; duplicate calendar dates with conflicting statuses are marked `calendar_conflict` and never treated as verified open. Security identity duplicates (security_id/ISIN) and inverted lifecycle intervals are flagged in `input_validation_issues` and block proposals. The applicable lifecycle start is `max(classification_trading_start_date, lifecycle_valid_from)`; when absent the row is `LIFECYCLE_START_UNKNOWN_REVIEW` — archive start is never used as proof of lifecycle commencement.

Coverage is measured separately per symbol over `[lifecycle_start, candidate]`:
- **floorsheet file availability** — fraction of denominator sessions with a floorsheet file;
- **valid contract coverage** — fraction whose session has >0 contract rows (header-only/truncated files do not count);
- **official session reconciliation** — floorsheet session aggregates (contract count, share volume, turnover, traded securities) reconciled against official NEPSE controls (`official_market_summary_raw` + `market_summary_daily`) within 0.5% per control; `RECONCILED_MATCH` requires all four controls;
- **historical lifecycle coverage** — complete only when the denominator has zero unresolved dates and every denominator session has file + valid contracts.

The denominator includes every verified-open session **plus unresolved dates**: non-verified-open calendar rows that are not verified-closed (e.g. `project_accepted_open`, conflicts) and floorsheet file dates absent from the calendar. Unresolved dates can never silently disappear. Header-only, truncated, malformed or unreconciled floorsheets are not proof of complete sessions.

Any staged archive reporting a positive-volume date earlier than the candidate vetoes the proposal when that date is a verified-open session (`EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW`); earlier observations on unresolved/closed/unknown dates are contradictions requiring investigation (`EARLIER_OBSERVATION_UNRESOLVED_SESSION_REVIEW`), never ignored.

A first-execution proposal additionally requires the candidate session to be `RECONCILED_MATCH` against official controls; otherwise the row is `OFFICIAL_SESSION_RECONCILIATION_MISMATCH_REVIEW`, `OFFICIAL_SESSION_RECONCILIATION_PARTIAL_REVIEW` or `OFFICIAL_SESSION_RECONCILIATION_UNAVAILABLE_REVIEW`.

`earliest_observed_positive_volume_date` is the earliest positive-volume observation in the tape — it is **not** an established first-executed trade. `official_listing_date`, `exchange_reported_trading_start_date`, `earliest_observed_positive_volume_date`, `proposed_first_executed_trade_date` and `independently_established_first_executed_trade_date` are maintained as separate fields and never substituted. `established_first_executed_trade_date` and `independently_established_first_executed_trade_date` are always empty; `admitted_records=0`. Unresolved equities are queued in `lifecycle_review_queue.csv` with explicit review reasons.

Decision-critical inputs (security master, calendar, source registry, lineage evidence, lifecycle references, broker coverage, code and tests) are pinned in `decision_inputs_manifest.csv`.
