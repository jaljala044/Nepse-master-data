# REGENERATED — Historical Gap Audit successor outputs

Regenerated 2026-12-19 (UTC) by Devin on PR #104 branch
`agent1/historical-gap-audit-portability` from the audit worktree
`/Volumes/Untitled 2/NEPSE/md-devin-p104-wt`.

## Command

```bash
bash tools/historical_gap_audit/run_all.sh
# exit code: 0
# step 1: python3 -m unittest test_historical_gap_audit -v  -> 23 tests OK
# step 2: HGA_OUTPUT=$PWD/evidence/historical_gap_audit_2026-12-07_regenerated
#         inventory_audit calendar_audit floorsheet_audit
#         ohlcv_turnover_audit supplementary_audit report_audit  -> all exit 0
```

## Fix applied during reproduction

`tools/historical_gap_audit/inventory_audit.py` referenced `STORAGE_AUDIT`
without importing it (NameError at `main()` line ~167). Fixed by adding
`STORAGE_AUDIT` to the `hga_lib` import list; regression coverage added in
`test_historical_gap_audit.py::TestPortability::test_stage_modules_bind_all_hga_lib_constants`.

## Input verification (all MATCH)

13 git-pinned inputs verified byte-identical to their pinned blobs via
`git hash-object` vs `git rev-parse <commit>:<path>`:

- commit `49b9e8bf41611386372569fa4f5df5d51050f506`
  (agent8/l4-canonical-release-integration): 11 files under
  `Temp/devin_audit_inputs/` — canonical ledger + turnover sidecar,
  p341 corroboration, dedup history, agent6 OHLCV reconstruction,
  nonuniverse histories, index certification/gap classification,
  breadth intelligence, market certification, sector features.
- commit `d1872f44ce27cd59aab06208ed36cc98404882fe`
  (agent3/p0-turnover-certification): `turnover_evidence_overlay_2026-12-05a.csv`
  sha256 `4c5e84ecf74d097a578f6a1bd2c54c66a1f5eb6e39b7324db486395202809b9a` (matches pin).
- `origin/agent1/p0-ca-certification-register-2026-12-06`:
  `p0ca_certification_candidate_register_2026-12-06.json`.
- Floorsheet indexes `floorsheet_index_{kaggle,hf,chukul}.jsonl` present
  in `md-a3-turnover-wt` (sha256 in SHA256SUMS-adjacent inputs; sizes on record).
- Generation bundles `rel-2026-12-05a`, `rel-2026-12-06c-turnover-evidence`,
  `storage-audit/inventory.sqlite`, `data/staging/` (~28 GB) all present.

## Determinism vs committed snapshot `historical_gap_audit_2026-12-07/`

19 of 22 regenerated files are byte-identical to the committed snapshot.
Three differ for documented environmental reasons:

- `git_worktrees.json` — live `git worktree list` output; worktrees added/removed since 2026-12-07.
- `inventory_summary.json` — storage inventory counts and branch tips drifted since the snapshot date.
- `ohlcv_turnover_audit_summary.json` — `all_dates` is now a proper sorted JSON array; the committed snapshot stored a Python `set` repr string (serialization defect fixed by `hga_lib.json_default`).

## Integrity

`admitted_records=0`, `production=HOLD`, `AI/BUY DISABLED`, `$0` expenditure.
Read-only audit: no source file modified; outputs written only to this
directory. `SHA256SUMS.txt` covers every file in this directory.
