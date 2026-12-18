# P309 replacement execution contract

P308 is historical research evidence. Its four CSV/JSON artifacts are pinned to the
P308 baseline `f4c441c6779df82a368c222ac36fe6ccda211d22`. Do not regenerate,
overwrite, approve or admit them. The original P308 implementation is available
at that immutable commit; read-only helper tests remain for historical analysis.

The old P308 `run` and `validate` entrypoints now refuse execution. This includes
direct Python API calls and the CLI. They do not silently redirect to a new
schema or claim validation of the obsolete format.

Use the P309 replacement:

```sh
python tools/p309_consensus_correction_staging.py validate --output-dir evidence/p309_run_2026-12-17_ci50114361497
# Only when a fresh evidence generation is required, choose a new path:
python tools/p309_consensus_correction_staging.py run --output-dir path/to/new-versioned-output
```

Master admission checks runs the complete suite, including permanent bundle digest
verification, legacy path refusal, synchronized tamper tests and cross-bundle
research/admission isolation. The branch-specific P308 regeneration workflow
from #145 is not carried forward: it targets the obsolete schema; the P309
versioned evidence is committed and qualified by the existing read-only CI.
No additional artifact upload or separate regeneration workflow is required
for this qualification candidate.

This execution contract does not certify upstream lineage, PIT, corporate
actions or actual raw-archive provenance, and does not close #34. All 14
requests / 16 fields remain blocked; zero admissions, production HOLD.
PR #148 recovery changes are separately owned and must pass review before
integration acceptance. Do not merge without separate review and authorization.
