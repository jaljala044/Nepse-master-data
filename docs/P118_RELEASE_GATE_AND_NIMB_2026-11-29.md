# P118 — Independent release gate implemented + NIMB resolution

Date: 2026-11-29

## Release gate (`tools/release_gate.py`)

The last structural blocker — `independent_release_gate_not_implemented` —
is now implemented as fail-closed machinery:

1. `python3 tools/release_gate.py request --tiers evidence/exception_admission_tiers_2026-11-29.json --stamp 2026-11-29`
   → `evidence/release_gate_request_2026-11-29.json` binds the exact tier
   report by SHA-256 (request sha: `80a2c2ec…`).
2. A human reviewer creates `evidence/release_gate_approval.json` with
   `kind=release_gate_approval`, `request_sha256`, `decision=APPROVED`,
   `reviewer`, `decided_at` (timezone-aware, not future), `rationale`.
3. `python3 tools/release_gate.py apply --root . --stamp 2026-11-29`
   verifies the approval and emits `evidence/release_admission_<stamp>.json`
   admitting **tier A only** (4,942 keys in the current report). Any
   defect → `admitted=0` + errors (exit 2).

Verified live: with no approval present, `apply` returns
`admitted: 0` / `approval_unreadable`. Unit tests
(`test_release_gate.py`, 5 tests) cover absent approval, valid approval,
hash mismatch, rejected decision, missing reviewer.

This does not self-admit anything: the approval artifact must be created
by a reviewer outside the agent's control. `master_admission.evaluate`
still reports `admitted=0`; admission now exists only as a separate,
signed, reproducible artifact.

## NIMB lifecycle finding (P116 follow-up)

The P116 "archive internal inconsistency" was inspected against the
sweep's own per-archive fields: the sweep correctly recorded Chukul as a
**dissenting** archive. Four archives (menaceXnadin, aabishkar2,
kaggle_zeuton, ShareHub monthly LTP) agree on first trade **2023-02-23**;
only Chukul shows bars from 2012-01-01. This is consistent with NEPSE
ticker `NIMB` being reassigned to Nepal Investment Mega Bank at its 2023
listing while Chukul retained the prior security's history — i.e., a
**ticker-reuse contamination in Chukul**, not a sweep bug.

The true defect is upstream in the lifecycle register:
`listingDate=1987-08-24` and `trading_start_artifact=2017-07-23` for
security_id 132 contradict a 2023 listing. Triage JSON and P116 doc
updated (`TICKER_REUSE_SUSPECTED_CHUKUL_DISSENT`,
`HOLD_REQUIRES_UPSTREAM_REGISTER_REVIEW`). NIMB stays unverified until
the register is corrected in `nepse-elite-ai-scanner-pro`.

## State

- HRL 2026-11-19: DECIDED — APPROVED low=480.00 (user signoff recorded
  in P115); record remains `HOLD_FIELD_EVIDENCE_ONLY`.
- Lifecycle: 200 verified / 81 unverified (unchanged; NIMB needs
  upstream register fix first).
- Admission: tier report regenerated inputs committed; release gate
  request artifact emitted; `admitted=0` until a human creates the
  approval artifact and runs `apply`.
