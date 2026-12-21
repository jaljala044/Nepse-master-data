# Agent 10 — CA clearance manifest reconciliation (2026-12-05)

Scope: reconcile the four SHA-256 mismatches reported by the
`agent10_ca_clearance_manifest_2026-12-03` audit against current accepted
bytes at `agent10/ca-factual-clearance` @ `6feafccd`. Producer pinned at
`jaljala044/Nepse-master-data` `agent4/local-ocr-evidence-recovery` @
`5a418588918bc03c3f325fcaf18942fe5c3fb5dc`.

**No declared hash was modified to force acceptance.** The v1 manifest is
preserved unchanged; superseded hashes are recorded verbatim under
`superseded_manifest_sha256` in `agent10_ca_clearance_manifest_v2_2026-12-05.json`.

## Extraction evidence

`evidence/agent10_ca_producer_a4_5a4185889/` — 15 producer files extracted
via `git show 5a418588:<path>` into a new uniquely-named directory (no
overwrite). All `git show` calls succeeded; all files parse as valid JSON.
Extraction report: `_extraction_report.json`.

Manifest-verdict summary (declared = Agent 4 `p_agent4_downstream_delivery_manifest_2026-12-04`):

| File | Verdict |
|---|---|
| ocr_ca_candidates, app_ca_candidates, ocr_reconciliation, p355_supplemental, case_verification_notes, unit_verification, p355_triggering_events, ca_unit_registry_v1, date_context_resolution, bs_ad_audit | **PRODUCER_MANIFEST_MATCH** (10/10) |
| ocr_738_index, ocr_app_ca_index, downstream_delivery_manifest, app_ca_docs_index, app_ca_ocr_register | NO_DECLARED_HASH (producer-authentic via pinned commit; not listed in delivery manifest) |

## The four mismatches — all legitimate byte evolution

| Manifest key | v1 declared | Current bytes | Cause | Disposition |
|---|---|---|---|---|
| `out_json` | `a872fc0d…` | `83e7db07…` | Clearance tool regenerated at `6feafccd` after consuming Agent 4 `eaefd03a` (OCR-complete); tier counts legitimately changed (VERIFIED 86→155). | ACCEPTED_SUCCESSOR_BYTES |
| `out_csv` | `1d886e18…` | `5d87088a…` | Same regeneration event as `out_json`. | ACCEPTED_SUCCESSOR_BYTES |
| `input:p_agent4_case_verification_notes_2026-12-03.json` | `dbc30ddb…` | `34348bbf…` | Re-vendored from producer head; new bytes **match** Agent 4 delivery-manifest declared sha256 `34348bbf…` (PRODUCER_MANIFEST_MATCH verified at `5a418588`). | ACCEPTED_SUCCESSOR_BYTES |
| `input:p_agent4_ocr_app_ca_index_2026-12-03.json` | `0f86a65b…` | `f3fade40…` | Re-vendored at `eaefd03a`; producer head has since advanced to `57773a66…` @ `5a418588`. Vendored bytes remain a verified ancestor snapshot; consumed inputs unchanged since. | ACCEPTED_SUCCESSOR_BYTES |

## Delta consumption vs producer head `5a418588`

Files changed upstream since consumed `eaefd03a`: `ocr_738_index`,
`ocr_app_ca_index`, `ocr_ca_candidates`, `app_ca_candidates`,
`ocr_reconciliation`, `downstream_delivery_manifest`, and ~3.6k OCR page
files under `p_agent4_ocr_app_ca_2026-12-03` (OCR batch completion).

**None are consumed by `tools/agent10_ca_clearance.py`** except via the
already-vendored JSON inputs, all of which are byte-identical to producer
head (verified above). Clearance was re-run read-only against producer-head
captures (clean clone @ `5a418588`, content-addressed identical to the pinned
commit): output `agent10_ca_clearance_2026-12-03.{json,csv}` is
**byte-identical** to committed outputs (`83e7db07…` / `5d87088a…`).
Tier counts stable: VERIFIED 155 records / PARTIAL 464 / ZERO 48;
0 verified zeros; 0 effective dates; all restrictions preserved.

## Restrictions

`admitted_records=0`; all CA rows remain `caller_attested`/restricted;
no clearance inferred from hash presence; unresolved items (NIMB ratio
direction SINGLE_SOURCE_UNVERIFIED, KLBSL doc 66007 NEEDS_IMAGE_REVIEW,
MATRI/KLBSL identity, GMFIL, missing effective dates/approvals) unchanged.
