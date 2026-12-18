# P4.44 successor matrix

Source matrix recovered from [SMC run 46041575399, artifact 15221155794](https://github.com/jaljala044/nepse-smc-data/actions/runs/46041575399/artifacts/15221155794). The gzip copy preserves the original CSV bytes on decompression. [Original validation](https://github.com/jaljala044/nepse-smc-data/blob/5d8ef37375b1cf10005c7db2fe6b23fbb39a8873/reference/P444_REPEAT_PAIR_EXECUTION_EVIDENCE_AUDIT_2026-11-27.md).

The successor uses the baseline G12 and P131 files and the pinned [NEPSE session calendar](https://github.com/jaljala044/nepse-smc-data/blob/5d8ef37375b1cf10005c7db2fe6b23fbb39a8873/reference/nepse_canonical_session_calendar_2025-2026.csv). G12 matching adapts the inclusive interval, exact symbol, and overlap handling of [Agent 2's identity reconciler](https://github.com/jaljala044/Nepse-master-data/blob/ce692bcf8183ec9941cd4b25c7c0e4c16b5bb9b3/tools/reconcile_agent2_identity_exceptions.py). It avoids importing the extension-specific archive pipeline.

Each endpoint preserves the original source blob, path, and source row. Each pair preserves its original columns and links to both endpoints. G12 interval matches and date-scoped calendar closures are separate review findings. An observed first trade or listing date provides context and does not prove execution on a pair date. All pairs remain HOLD, with no promotion or admissions.

The hosted workflow performs two physical builds, compares their bytes and the committed manifest, then uploads both full CSVs and the generated manifest. Download this output from the qualification run.
