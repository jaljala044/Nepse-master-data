# P309 — targeted duplicate reconciliation + NMB low-price resolution

Stamp: `2026-12-17` · Branch: `chatgpt/p309-fallback-validation-20261217` (PR #148)
Research-only. `admitted_records=0`, `production_activation=false`.

## Scope

Numerical resolution of the six unresolved rows in
`evidence/p309_exact_key_candidate_disposition_2026-12-17.csv` against actual
local floorsheet archives (`data/staging/nepse_historical_floorsheet`,
byte-identical to `kaggle_floorsheet`). The eleven `CANDIDATE_RETAIN_RECON` rows
(including the 2016-07-04 NMB low held after the NPR 1 turnover delta was
identified) remain unmodified.

## Volume disputes — resolved

`tools/p309_targeted_duplicate_reconciliation.py` run on the three real
floorsheets (SHA-256 pinned in
`evidence/p309_targeted_reconciliation_results_2026-12-17.json`). All four keys
returned `DUPLICATE_DELTA_RECONCILED`: the raw tape contains exact-duplicate
contract rows (identical buyer/seller/quantity/rate/amount signature), and the
deduplicated volume equals the control value.

| date | symbol | raw vol | dup contract(s) | corrected vol |
|---|---|---|---|---|
| 2015-08-06 | KMCDB | 4214 | 201508062661619 (+20) | 4194 |
| 2015-08-06 | SHPC | 9808 | 201508062661642 (+18) | 9790 |
| 2016-06-09 | NBL | 47511 | …3421197 (+200), …3421198 (+300) | 47011 |
| 2016-07-25 | HIDCL | 45174 | 201607253655687 (+56) | 45118 |

Disposition: `CANDIDATE_CHANGE_TO_CONTROL`, status `NUMERICALLY_VERIFIED`.

## NMB low-price basis — one candidate, one hold

- **2015-11-29 NMB:** the floorsheet contains a valid recorded execution
  (contract `201511292849125`, 4,178 @ 274.0 = 1,144,772). Floorsheet
  turnover matches the official API total exactly (3,104,379). The official
  daily-bar low is 404.0, while SocrateAI reports 415.0. This is a price-basis
  distinction and a third-source disagreement, not an erroneous transaction.
  The raw tape print remains unchanged. A separate reconstructed daily-bar
  copy may stage low=404.0 with an explicit
  `OFFICIAL_DAILY_BAR_LOW_EXCLUDES_VALID_FLOORSHEET_PRINT` basis label; this is
  still research-only and source-lineage acceptance remains outstanding.
- **2016-07-04 NMB:** the floorsheet low is 587.0 and the proposed official
  daily low is 789.0, but turnover is 17,094,639 versus official API
  17,094,640 (NPR 1 difference). `turnover_match=false`; the exact control
  check does not pass. Keep the reconstructed low 587.0 unchanged and hold
  the 789.0 candidate as `PENDING_NUMERICAL_ACCEPTANCE` until the delta and
  price basis are independently resolved. Do not stage this correction.


## Isolated staging integration

The previous staging run was performed by the pre-hardening tool and is
not accepted as proof of the corrected implementation. The tool is being
hardened before any rerun. The intended eligible scope is five candidates
(four duplicate-volume corrections plus the 2015-11-29 NMB derived daily-bar
low); 2016-07-04 NMB remains held. Any rerun must use an isolated directory
under `data/staging`, verify all pinned evidence inputs and exact key coverage,
publish atomically, and leave every source file unchanged.

- Only the dispositioned field may change in a derived copy; dependent raw-tape
  aggregates (`turnover`, `txn_count`) remain unchanged.
- The 2016-07-04 NMB low must remain 587.0 in the staging output.
- `--verify` and `--rollback` must recompute trusted inputs and fail closed;
  rollback withdraws by no-replace capture and retains the verified bundle for operator-controlled disposal; it does not automatically delete captured files.
- The earlier corrected-tool run predates the retained-capture contract and is not evidence of current owner-archive rollback/recovery. No canonical admission or production activation.

## Counts

numeric candidate rows eligible for research staging: 5 · held: 1 (NMB 2016-07-04) · approvals: 0 · admissions: 0 · unchanged records:
all others byte-identical.


## P309 staging hardening update — 2026-12-17

The research-only staging utility has been hardened after code review:

- Git blob pins now use the canonical Git object header (including its NUL byte).
- Disposition, P306/P307, P272/P301, P309 result JSON and five P213 daily source files are pinned before staging. The validator binds all six exact target keys to their source-row evidence, validates duplicate-contract details and NMB price-basis/turnover controls, and requires exactly five eligible rows while retaining the 2016-07-04 NMB low as held.
- Output paths are checked lexically before resolution so symlink destinations are rejected. Destinations must be direct, non-dot-prefixed children of `data/staging`; dot-prefixed names are reserved for in-flight working directories and rollback captures.
- Publication builds the complete bundle (manifest last) in a private `.p309-exact-key-*` sibling and publishes with an atomic no-replace rename (`renamex_np(RENAME_EXCL)`/`renameat2(RENAME_NOREPLACE)`), so an interrupted apply never leaves a partial directory at the destination and a concurrently appearing destination — including an empty directory — is adopted only after full winner verification; non-collision rename errors are propagated unchanged.
- Verification recomputes the expected outputs from pinned inputs rather than trusting the manifest. Rollback binds withdrawal to the verified instance: it captures the directory inode before verification, re-verifies the captured bundle at its private `.rollback-*` name, and retains the verified capture and authorization marker; it does not automatically delete captured files. Restoration uses no-replace semantics and reports any preserved residue path.
- Recovery: `--recover --out <path>` verifies and retains rollback captures. PID-shaped apply-temp residue is also retained because its name does not prove tool ownership; recovery does not recursively delete it.
- Matching is by exact date/symbol/field keys, including safe handling if multiple fields for one symbol occur on a date.

Regression tests cover apply/readback, replay, output tampering, pending-row exclusion, symlink/dot-prefix/nested-destination rejection, preservation of existing destinations, interrupted-write cleanup, concurrent-publisher adoption, rollback instance binding, captured-bundle re-verification and residue recovery. Tests use isolated temporary fixtures. Filesystem durability and rename fault cases patch `os.fsync` and `_rename_noreplace` to inject failures/races; verification is patched where a test simulates a concurrent change. They do not certify the external archive files. The 2026-12-17 execution against pinned local P213 sources (four corrected dates plus the held 2016-07-04 NMB bar at 587.0) predates the retained-capture contract and is evidence only for that earlier revision. Exact-head CI validates the current non-destructive behavior on isolated fixtures; rollback/recovery against the owner archive has not been run, and physical cleanup remains pending operator-controlled review. No canonical admission or production activation is authorized.

## Non-destructive rollback/recovery contract (2026-12-19)

This supersedes the earlier automatic deletion steps for rollback captures.
A same-UID writer can replace directory entries or modify an already-open file
after a hash check. Directory descriptors, advisory locks and an extra stat
cannot supply exclusive filesystem control over a hostile same-UID writer.

- Rollback atomically withdraws the verified publication using a no-replace
  capture, validates its identity and bytes and retains the entire bundle and
  authorization marker. It reports `unpublished`, `retained_capture` and
  `physical_cleanup_pending: true`; it does not report physical deletion.
  The public path may subsequently be reused for a fresh publication.
- Recovery validates a dead owner's marker, directory identity, manifest pin
  and payload bytes as before. A successful result reports
  `mode: verified_capture_retained` and `verification_scope: observed_snapshot_only`.
  This is not a guarantee against edits after verification. Tampering or
  replacement detected during checks is refused; all evidence is retained.
- Physical disposal is intentionally outside the automatic capture workflow.
  It requires an operator-controlled, exclusively owned workspace; never use
  a recovery marker alone as authority to delete records. Captures consume
  storage until the operator disposes of them. The apply-temp cleanup behavior
  is unchanged and is outside this capture-specific contract.
- Pending authorization markers use short same-directory temporary names.
  Unrepresentable residue PIDs are refused with a JSON error.

No canonical data, source pins, scoring or admission gates are changed.

Rollback uses a bounded `.p309-capture.rollback-<pid>-<token>` fallback
when the publication-derived capture fails the recovery-name grammar or the
authorization sidecar exceeds the filesystem component limit (measured in
encoded bytes). The bounded name includes a hash of the public basename so a
retry can identify the original withdrawal. A retained capture blocks another
rollback at that public path until an operator reviews/disposes of the prior
capture; this prevents a retry from withdrawing a successor publication.
This also covers short publication names containing newlines. Existing
long-name publications can be withdrawn without changing the recovery residue
grammar.

Apply-temp recovery no longer recursively deletes a PID-shaped directory:
the name alone does not prove ownership. Unverified apply residue is retained
and reported for operator-controlled cleanup in an exclusively owned workspace.
