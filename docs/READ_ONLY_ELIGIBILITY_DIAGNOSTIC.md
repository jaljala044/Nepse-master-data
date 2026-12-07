# Read-only eligibility diagnostic

The tool is diagnostic only. It never changes the canonical ledger, turnover
sidecar, corporate-action mapping, eligibility flags, or production state.

## Inputs

- Canonical certification ledger: evidence/canonical_record_certification_2026-12-05a.csv
- Agent-3 turnover overlay: evidence/a3_p0_turnover/turnover_evidence_overlay_2026-12-05a.csv
- Agent-1 corporate-action mapping: evidence/p0ca_ledger_ca_mapping_2026-12-06.csv

The ledger and turnover overlay use the SHA-256 pins recorded in the audit.
The corporate-action mapping pin must be supplied explicitly after reviewing
the exact file, preventing silently changed evidence from being accepted.

## Run

    LEDGER="evidence/canonical_record_certification_2026-12-05a.csv"
    OVERLAY="evidence/a3_p0_turnover/turnover_evidence_overlay_2026-12-05a.csv"
    CA_MAP="evidence/p0ca_ledger_ca_mapping_2026-12-06.csv"
    shasum -a 256 "$CA_MAP"
    python3 tools/eligibility_diagnostic.py \
      --ledger "$LEDGER" --turnover-overlay "$OVERLAY" --ca-mapping "$CA_MAP" \
      --expected-ca-mapping-sha256 "<reviewed-64-character-sha256>" \
      --out-dir evidence/eligibility_diagnostic_2026-12-07
    python3 -m unittest test_eligibility_diagnostic -v

## Outputs

- eligibility_record_diagnostic.csv: exact (symbol, security_id, trade_date) row per ledger record, gate values, blockers and evidence overlap.
- eligibility_cohort_summary.csv: blocker combinations ranked by population.
- eligibility_diagnostic_summary.json: input hashes, before/after counts and fail-closed status.

## Safety

- A two-source exact turnover candidate is AVAILABLE_NOT_IMPORTED, not certified.
- NO_DETECTED_CA_EVENT_IN_WINDOW is not proof that no corporate action occurred.
- UNVERIFIED PIT and adjusted-series fields remain blockers.
- Before/after eligibility is identical; admitted_records remains zero.
- REVIEW_REQUIRED is not admission, certification, BUY, or production approval.
- Exact one-to-one joins are required; missing or duplicate CA mappings abort.
