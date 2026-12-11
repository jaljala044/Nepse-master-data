# Read-only historical eligibility diagnostic

This tool creates a record-level *diagnostic* from the canonical certification ledger, turnover sidecar, turnover overlay, the pinned P0-CA per-ledger mapping, and P275 corporate-action review evidence. It does not repair data, change an eligibility field, write to the source files, or admit records.

## Required inputs

All five inputs are mandatory and must be SHA-256 pinned on the command line:

- `--ledger`: exact canonical certification CSV with `symbol,security_id,trade_date` identity and the existing gate columns.
- `--turnover`: canonical turnover sidecar keyed by the same three identity fields.
- `--overlay`: turnover evidence overlay keyed by the same identity fields; each matched row's `sidecar_sha256` must equal the actual SHA-256 of the supplied sidecar.
- `--blockers`: the existing P0-CA per-ledger mapping (`symbol,security_id,trade_date,ca_clearance,point_in_time,adjusted_series_eligible`) at `evidence/p0ca_ledger_ca_mapping_2026-12-06.csv`, commit `60dd691b96fbac2fd9de5c7cb486e621977067b5` (PR #101). The CLI accepts only this pinned Git blob. A normalized gate register (`symbol,security_id,trade_date,gate,status,blocker_code`) is not accepted through `--blockers`; `normalize_blockers()` accepts it only when called directly. The mapping contains 211,311 rows and preserves `UNVERIFIED` statuses for CA, PIT and adjusted series; `NO_DETECTED_CA_EVENT_IN_WINDOW` is not clearance. Its raw-file SHA-256 is computed from the pinned checkout and validated with the immutable Git blob pin.
- `--ca-evidence`: P275 official NEPSE company-news reconciliation (`symbol,event_date,verdict,...`) at `evidence/p275_ca_official_news_reconciliation_2026-12-01.csv`, commit `e9938f9a7d8de1edc79fcadd891466ac9aedc7a3`. It joins exact `symbol + event_date` to ledger `symbol + trade_date`; ambiguous and unmatched events are counted, never forced to a security. This is review evidence only and does not clear CA or authorize adjustment factors. Its raw SHA-256 is computed from the pinned checkout and validated with the immutable Git blob pin. Missing gate coverage is a blocker, never a pass.

External blocker statuses `PASS`, `VERIFIED`, and the narrowly allowed `NOT_APPLICABLE` are non-blocking. Any other status is retained as a blocker. The diagnostic does not infer a pass from absent rows.

## Example invocation

Use independently verified raw-file SHA-256 values. Do not substitute Git blob SHA-1 values. The utility also verifies all five inputs against immutable Git blob SHA-1 pins and records their source repository, commit, and path. The P275 CA reconciliation is pinned to Git blob SHA-1 `3c1b2597c641bbb6da647272e026edd3a53aa7a7`. Existing published SHA-256 pins: ledger `cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31`; turnover sidecar `ff57874997d26c158c0ca7be00ed75fa25de27d7747978106b47988f903b01f1` (bound by the overlay); overlay `4c5e84ecf74d097a578f6a1bd2c54c66a1f5eb6e39b7324db486395202809b9a`. Compute the P0-CA mapping SHA-256 from the exact pinned checkout with `shasum -a 256 evidence/p0ca_ledger_ca_mapping_2026-12-06.csv`.

```bash
python3 tools/historical_gap_audit/eligibility_diagnostic.py \
  --ledger /inputs/canonical_record_certification_2026-12-05a.csv \
  --ledger-sha256 "$LEDGER_SHA256" \
  --turnover /inputs/canonical_record_turnover_2026-12-05a.csv \
  --turnover-sha256 "$TURNOVER_SHA256" \
  --overlay /inputs/turnover_evidence_overlay_2026-12-05a.csv \
  --overlay-sha256 "$OVERLAY_SHA256" \
  --blockers /inputs/p0ca_ledger_ca_mapping_2026-12-06.csv \
  --blockers-sha256 "$BLOCKERS_SHA256" \
  --ca-evidence /inputs/p275_ca_official_news_reconciliation_2026-12-01.csv \
  --ca-evidence-sha256 "$CA_EVIDENCE_SHA256" \
  --output /tmp/historical_eligibility_diagnostic.csv \
  --summary /tmp/historical_eligibility_diagnostic.json
```

The P0-CA mapping is a committed, record-level input; use its exact pinned commit and verify its SHA-256 locally before running. The command rejects a different Git blob even if a caller supplies a matching self-computed SHA-256. It does not independently clear any CA, PIT or adjusted-series blocker. If a newer mapping is used, update `SOURCE_PINS["blockers"]` in `tools/historical_gap_audit/eligibility_diagnostic.py` to the exact commit, path and Git blob SHA-1 before running, and verify the raw SHA-256. A missing source or unavailable register is a hard stop; do not create an empty file to make the command pass.

## Existing turnover evidence cohorts

The pinned A3 overlay already reports the following 127,777 missing-turnover breakdown: 34,362 multi-source exact-agreement candidates (not imported), 88,560 single-source-only records, 1,712 multi-source conflicts, and 3,143 with no floorsheet coverage. The 83,534 existing sidecar rows split into 74,577 floorsheet corroborations, 8,947 official corroborations, 8 rounding variances, and 2 floorsheet conflicts. The diagnostic preserves these as separate record-level recovery cohorts; it never converts candidate values into canonical turnover or admission.

The P0-CA mapping reports CA, PIT and adjusted-series eligibility as UNVERIFIED for all 211,311 rows. The P275 official-news reconciliation has 80 events: 62 corroborated, 2 nearby-review and 16 with no feed-window result. In the current exact-key run, 43 events match a unique canonical ledger symbol/date and 37 do not. The separate `ca_event_reconciliation.csv` classifies every event as exact match, symbol-present/date-absent (with nearest prior/next ledger dates and calendar-day distances), symbol-absent, or ambiguous security identity. Nearest dates are diagnostic context only; they are never fuzzy joins. All P275 verdicts remain review evidence and do not clear CA or authorize adjustment factors. Consequently, even rows with corroborated canonical turnover remain blocked pending independent resolution of those gates.

## Output guarantees

- One output row per canonical ledger row, in original input order.
- Composite identity `symbol + security_id + trade_date` is validated and duplicates are rejected.
- A row-level SHA-256 binds the original ledger row contents and identity.
- Exact-key turnover overlap is reported separately for sidecar and overlay.
- Overlay-to-sidecar hash mismatch blocks the record.
- Every blocker combination and recovery cohort is preserved.
- Every P275 event is preserved in a separate `ca_event_reconciliation.csv`; unmatched events are classified without fuzzy joins or inferred ex-dates.
- Before/after admission values are identical; summary states `admission_status_mutated=false`, `admitted_records=0`, `production=HOLD`, and `ai_buy=DISABLED`.
- Report destinations are rejected if they resolve to an input or alias one through an existing hard link; all three report paths must be distinct.
- Each input file is read once into an immutable in-memory byte snapshot. SHA-256 and Git blob SHA-1 are verified against that same snapshot, CSV parsing consumes those exact bytes, and the turnover sidecar digest used for overlay binding is the snapshot digest. The summary records those verified snapshot hashes; later filesystem changes cannot alter the bytes used by the current diagnostic run.
- If a staged CSV or summary write/flush/fsync fails, its helper removes the partial temporary file before re-raising the original error.

- CSV reports are staged to same-directory temporary files and atomically replaced; the JSON summary is published last and carries a deterministic run ID plus SHA-256 digests for both CSVs, allowing reviewers to detect an interrupted/mixed report set.
- A clean diagnostic row is only an independent-review candidate, not an approval or admission.

## Validation

```bash
python3 -m unittest test_eligibility_diagnostic -v
HGA_INPUT_TURNOVER_OVERLAY=/inputs/turnover_evidence_overlay_2026-12-05a.csv python3 -m unittest test_historical_gap_audit -v
# Set HGA_INPUTS or matching HGA_INPUT_* variables for other non-default inputs.
```

The diagnostic's five exact source files are now available in GitHub and are checked out by the `Master admission checks` workflow using sparse, commit-pinned checkouts. The workflow runs the 211,311-row diagnostic and uploads the record-level CSV plus JSON summary as an immutable Actions artifact. The separate original 28 GB staging audit is not rerun by this utility; its source files and audit artifacts remain untouched.

## Historical value certification reporting

The diagnostic now emits separate raw-price ledger attestations, volume evidence and turnover-value evidence. A raw price attestation is not a newly executed OHLC cross-provider comparison and is not proof of volume agreement. Existing official/floorsheet corroboration is labelled as pinned evidence. Matching exact multi-provider turnover values without independently authenticated lineage remain MATCHED_LINEAGE_UNVERIFIED; conflicts and malformed source details are withheld. The helper does not upgrade owner assertions without authenticated exact-key decisions. Local recovery and owner evidence import remain pending; no production gates are changed. Summary counts reconcile independently to the ledger population for each category.
