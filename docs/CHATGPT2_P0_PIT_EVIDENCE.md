# P0 PIT evidence candidate contract

Based on master PR #96 3eb9dec0ce3cd9ea70b4e4185cd8da711a2d4ae8, producer PR #81 eada8daa72dad532a770e9542dbf4fce6c507669, scanner #566 d2bd1be661c7457a3a9fced1ee3c025e65ef4d7f and #583 e274621fc9bba3af08e8e8c493389f5bc306c50f.

T01: P278 contains a timestamp-check comment but no actual timestamp comparison; scanner point_in_time.py only checks available_at. This standalone producer candidate gate does not replace existing consumer or release gates.
T02: reuse full-ledger audit: 211311 PIT-unverified keys, 204 symbols; ledger has no source identifier or timestamp fields. t09 mazinod13/yonepse evidence measures transaction chronology, not original publication/availability. CA OCR ledger is unverified. Source-level key joins remain missing.
T03/T04: separate trade date, published_at, retrieved_at, evidence_available_at, revision_published_at. Strict offset timestamps, Nepal date from IANA zone, trusted verified-session close rather than guessed weekly calendar.
T05: conservative contemporaneous capture only; later retrieval cannot prove historical availability. No archive attestation pathway yet.
T06: corrected and adjusted versions are withheld entirely until immutable version-chain review exists. No assertion of complete revision handling.
T07: trusted external manifest digest, candidate canonical JSON digest, exact source bytes digest, record key, release/generation IDs, verified session close and review evidence required. External authority must authenticate manifest and attest source-to-record extraction; hash consistency alone cannot prove source claims. Candidate is review-only, never admitted.
T08: synthetic regression suite and full immutable ledger unresolved register in CI. 
T09: existing chart and research quarantine contracts from #583 reused; no consumer modifications. End-to-end exact integrated-head verification remains Agent 6/9/11 scope.
T10: register generated from committed ledger, reproducible SHA-256, empty timestamps retained; no source invented. CI outputs register digest and summary; full register can be regenerated. No raw data changes.
Independent acceptance remains 14/40. Production HOLD; AI/BUY disabled; admitted_records=0; no paid infrastructure authorized.


## GitHub-hosted qualification evidence

Original PR #97 head `5db9de8d903f8e43192f05d0a683f4eaeb05be3b`:
- [PIT evidence candidate checks](https://github.com/jaljala044/Nepse-master-data/actions/runs/47609947248): SUCCESS; 22 synthetic tests, 211311 unresolved rows, 0 candidates, 0 admitted, identical two-pass register output.
- [Master admission checks](https://github.com/jaljala044/Nepse-master-data/actions/runs/47609947257): SUCCESS.
- Pinned input ledger SHA-256: `cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31`.
- Deterministic unresolved-register CSV SHA-256: `bcd9b7632fe3688faae4c4147b1dd33e3f89eeb4a02f65ecbe9defe830139f5a`.
- CI JSON summary SHA-256: `5e616bbc43ba222fdf2f60bbd3627acebdb2d4e63fa0dff92e834fe8d287a827`.

Later hardening rejects placeholder generation/release identities and adds five adversarial regressions. **The original successful CI is not acceptance of later commits.** Recheck exact-head CI before integrating. The hash equality only establishes reproducible derived bytes, not authenticated historical publication provenance.


## CodeRabbit follow-up: fail-closed publication and legacy compatibility (2026-12-06)

The pinned certification ledger CSV is now an explicit path trigger for the PIT evidence workflow. A ledger-only PR runs the full 211,311-key qualification; a changed ledger that does not match its pinned SHA-256 is intentionally blocked. Do not silently update the trust anchor or promote records.

The legacy `tools/p278_pit_gate.py` imports the candidate validator only when `--authenticated-register` is selected. Legacy mode retains its original startup dependencies; the candidate mode still requires IANA `Asia/Kathmandu` timezone data.

Unresolved registers are assembled in memory and written to a private `.pending` file in the output directory. After `fsync`, `os.link` atomically publishes the complete CSV at an unused destination without replacing existing evidence. The temporary link is removed afterwards. A killed writer can leave an orphan `.pending` temporary file, but cannot expose a partial CSV at the final pathname. Preserve unknown temporary files for forensic review rather than automatically promoting or deleting them.

If the writer successfully published but stdout or the process acknowledgement was lost, check the original ledger hash and row count, then verify without modifying the published CSV:

```bash
python tools/p278_pit_gate.py --authenticated-register \\
  --ledger 'evidence/bundle_payload_staging_bundle_rel-2026-12-05a_2026-12-05a/certification/canonical_record_certification_2026-12-05a.csv' \\
  --expected-sha cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0f2f80c69b6f31 \\
  --expected-rows 211311 --output '/path/to/existing/pit.csv' --verify-existing
```

`--verify-existing` emits `publication_status=VERIFIED_EXISTING` only when the existing complete CSV byte digest matches the independently rederived ledger register; missing or mismatched files fail closed. It does not create, overwrite, rename or promote evidence. A mismatch requires operator investigation, not deletion or repair. To generate a separate replacement, use a new unused output path after preserving the previous artifacts. The normal two-run CI output and hashes remain deterministic and unchanged.

Publication integrity does not establish authenticated publication chronology or source-to-record attestation. All ledger keys stay RESTRICTED, eligible=0, admitted_records=0, production HOLD, AI/BUY disabled, $0 extra spending.
